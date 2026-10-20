"""Real host sampling plus explicitly synthetic pricing/hardware fixtures."""
import json
import time
import importlib

import pytest


def metrics():
    return importlib.import_module("app.resource_metrics")


def test_real_monitor_is_json_safe_and_stops():
    monitor = metrics().ResourceMonitor()
    monitor.start()
    time.sleep(0.12)
    report = monitor.stop()
    json.dumps(report, allow_nan=False)
    assert report["duration_seconds"] > 0
    assert report["processes"][0]["peak_rss_bytes"] > 0
    assert report["system"]["ram_used_bytes"] > 0
    assert monitor.stop() == report
    assert not monitor._thread.is_alive()


def test_synthetic_cost_fixture_and_zero_vs_missing(monkeypatch):
    calculate = metrics().compute_task_cost
    config = {"currency": "MAD", "electricity_per_kwh": 2,
              "amortization_per_hour": 3, "cloud_per_hour": 4,
              "input_per_million_tokens": 5, "output_per_million_tokens": 6}
    result = calculate(1800, {"input_tokens": 1000000, "output_tokens": 500000}, 0.25, config)
    assert result["available"]
    assert result["total"] == 12
    assert result["missing_inputs"] == []
    assert calculate(0, energy_kwh=0, config=config)["components"]["electricity"] == 0
    assert "energy_kwh" in calculate(1, config=config)["missing_inputs"]
    monkeypatch.setenv("FORGE_COST_CONFIG", '{"currency":"MAD","cloud_per_hour":0}')
    assert calculate(1)["total"] == 0
    assert calculate(1, config={})["total"] is None
    for invalid in (True, -1, float("nan"), float("inf"), "2"):
        with pytest.raises(ValueError):
            calculate(invalid, config={})
        with pytest.raises(ValueError):
            calculate(1, config={"cloud_per_hour": invalid})
    with pytest.raises(ValueError):
        calculate(1, config={"cloud_per_huor": 1})


def test_synthetic_gpu_energy_has_measured_coverage_only(monkeypatch):
    module = metrics()
    monkeypatch.setattr(module.shutil, "which", lambda _: None)
    monitor = module.ResourceMonitor()
    monitor.start()
    monitor._halt.set()
    monitor._thread.join(4)
    monitor._gpu_devices = {}
    monitor._record_gpu([{ "uuid": "fixture", "power_watts": 100.0}], 10)
    monitor._record_gpu([{ "uuid": "fixture", "power_watts": 200.0}], 11)
    monitor._record_gpu([{ "uuid": "fixture", "power_watts": None}], 12)
    monitor._record_gpu([{ "uuid": "fixture", "power_watts": 100.0}], 13)
    device = monitor._gpu_devices["fixture"]
    assert device["energy_joules"] == 150
    assert device["power_coverage_seconds"] == 1


def test_training_context_reports_on_error(tmp_path):
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from training.resource_probe import measure_training
    destination = tmp_path / "report.json"
    with pytest.raises(RuntimeError, match="trainer failed"):
        with measure_training(destination) as measurement:
            raise RuntimeError("trainer failed")
    report = json.loads(destination.read_text())
    assert report["status"] == "error"
    assert report["resources"]["duration_seconds"] > 0
    assert measurement.report == report


def test_synthetic_torch_fixture_reads_every_device_without_reset(monkeypatch):
    from types import SimpleNamespace
    module = metrics()
    monkeypatch.setattr(module.shutil, "which", lambda _: None)
    cuda = SimpleNamespace(is_available=lambda: True, device_count=lambda: 2,
        max_memory_allocated=lambda i: [1024, 2048][i],
        max_memory_reserved=lambda i: [4096, 8192][i])
    monitor = module.ResourceMonitor(torch_module=SimpleNamespace(cuda=cuda))
    monitor.start()
    report = monitor.stop()
    assert report["torch"]["devices"] == [
        {"index": 0, "peak_allocated_bytes": 1024, "peak_reserved_bytes": 4096},
        {"index": 1, "peak_allocated_bytes": 2048, "peak_reserved_bytes": 8192}]
    assert report["energy"]["kwh"] is None
    assert report["energy"]["available"] is False


def test_gpu_command_is_fixed_and_timeout_is_reported(monkeypatch):
    module = metrics()
    monkeypatch.setattr(module.shutil, "which", lambda _: "fixture-nvidia-smi")
    def timeout(command, **kwargs):
        assert command[0] == "fixture-nvidia-smi"
        assert command[1].startswith("--query-gpu=")
        assert kwargs["timeout"] == 1.0
        assert "shell" not in kwargs
        raise module.subprocess.TimeoutExpired(command, 1)
    monkeypatch.setattr(module.subprocess, "run", timeout)
    monitor = module.ResourceMonitor()
    monitor.start()
    report = monitor.stop()
    assert report["gpu"]["available"] is False
    assert any("TimeoutExpired" in reason for reason in report["limitations"])


def test_partial_gpu_energy_cost_is_only_a_measured_subtotal():
    calculate = metrics().compute_task_cost
    coverage = {"complete": False, "scope": "GPU devices only; excludes CPU/RAM/host",
                "coverage": [{"uuid": "gpu0", "fraction": 0.01, "seconds": 1}],
                "missing_devices": ["gpu1"],
                "missing_intervals": [{"uuid": "gpu0", "seconds": 99}]}
    config = {"currency": "MAD", "electricity_per_kwh": 2}
    result = calculate(100, energy_kwh=0.25, config=config, energy_coverage=coverage)
    assert result["available"] is False
    assert result["total"] is None
    assert result["subtotal"] == 0.5
    assert result["subtotal_scope"] == "measured energy only plus other priced components"
    assert "energy_coverage" in result["missing_inputs"]
    assert result["energy_coverage"] == coverage
    assert "excludes CPU/RAM/host" in result["scope"]
    # Legacy external numeric energy retains its existing contract.
    assert calculate(100, energy_kwh=0.25, config=config)["total"] == 0.5
    complete = {"complete": True, "scope": coverage["scope"],
                "coverage": [{"uuid": "gpu0", "fraction": 1, "seconds": 100}]}
    assert calculate(100, energy_kwh=0.25, config=config, energy_coverage=complete)["total"] == 0.5
    # A contradictory complete flag must not hide observed gaps.
    assert calculate(100, energy_kwh=0.25, config=config,
                     energy_coverage={**coverage, "complete": True})["total"] is None
    assert calculate(100, config={"currency": "MAD", "cloud_per_hour": 0},
                     energy_coverage=coverage)["available"] is True
    for invalid in (True, {"complete": "true"}, {"complete": True, "coverage": [{"fraction": float("nan")}]}):
        with pytest.raises(ValueError):
            calculate(100, energy_kwh=0.25, config=config, energy_coverage=invalid)


def test_monitor_surfaces_missing_gpu_device_and_intervals(monkeypatch):
    module = metrics()
    monkeypatch.setattr(module.shutil, "which", lambda _: None)
    monitor = module.ResourceMonitor()
    monitor.start()
    monitor._halt.set()
    monitor._thread.join(4)
    monitor._record_gpu([{"uuid": "gpu0", "power_watts": 100},
                         {"uuid": "gpu1", "power_watts": None}], 10)
    monitor._record_gpu([{"uuid": "gpu0", "power_watts": 100}], 11)
    monitor._started = 0
    monkeypatch.setattr(monitor, "_sample", lambda: None)
    monkeypatch.setattr(module.time, "monotonic", lambda: 100)
    energy = monitor.stop()["energy"]
    assert energy["available"] is True
    assert energy["complete"] is False
    assert energy["missing_devices"] == ["gpu1"]
    assert energy["missing_intervals"] == [
        {"uuid": "gpu0", "seconds": 99}, {"uuid": "gpu1", "seconds": 100}]
    cost = module.compute_task_cost(100, energy_kwh=energy["kwh"],
        config={"currency": "MAD", "electricity_per_kwh": 2}, energy_coverage=energy)
    assert cost["total"] is None
