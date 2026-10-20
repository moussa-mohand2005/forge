"""Reporting failures must never replace the training outcome."""
import importlib.util
import json
from pathlib import Path

import pytest


_SOURCE = Path(__file__).resolve().parents[2] / "training" / "resource_probe.py"
_SPEC = importlib.util.spec_from_file_location("training_resource_probe_under_test", _SOURCE)
probe = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(probe)


class TrainerFailure(Exception):
    pass


@pytest.mark.parametrize("phase", ["initialization", "start", "stop", "write"])
@pytest.mark.parametrize("trainer_fails", [False, True])
def test_reporting_failure_preserves_training_outcome(tmp_path, monkeypatch, phase, trainer_fails):
    secret = "private credential in exception /private/training/location"
    stopped = []

    class Monitor:
        def __init__(self, **kwargs):
            if phase == "initialization":
                raise RuntimeError(secret)

        def start(self):
            if phase == "start":
                raise RuntimeError(secret)

        def stop(self):
            stopped.append(True)
            if phase == "stop":
                raise RuntimeError(secret)
            return {"duration_seconds": 1.5, "energy": {"kwh": None, "complete": False, "coverage": []}}

    monkeypatch.setattr(probe, "ResourceMonitor", Monitor)
    output = tmp_path / "report.json"
    if phase == "write":
        # A directory is a real unwritable report destination on every platform.
        output.mkdir()
    measurement = probe.measure_training(output, cost_config={})
    original = TrainerFailure("the actual trainer failure")
    ran = []

    def train():
        with measurement:
            ran.append(True)
            if trainer_fails:
                raise original
        return "training-result"

    if trainer_fails:
        with pytest.raises(TrainerFailure) as caught:
            train()
        assert caught.value is original
    else:
        assert train() == "training-result"
    assert ran == [True]
    # Cleanup is attempted even after partial start, unless construction failed.
    assert stopped == ([] if phase == "initialization" else [True])
    report = measurement.report
    assert report["status"] == ("error" if trainer_fails else "completed")
    assert report["reporting"]["available"] is False
    assert {"initialization": "monitor_initialization_unavailable",
            "start": "monitor_start_unavailable", "stop": "monitor_stop_unavailable",
            "write": "report_write_unavailable"}[phase] in report["reporting"]["reasons"]
    assert secret not in json.dumps(report)
    if phase != "write":
        assert report["resources"]["duration_seconds"] is None
        assert report["resources"]["energy"]["kwh"] is None
        assert report["cost"]["available"] is False
        assert json.loads(output.read_text())["reporting"]["available"] is False
    assert measurement.finish() is report
    assert stopped == ([] if phase == "initialization" else [True])


@pytest.mark.parametrize("supports_coverage", [False, True])
def test_cost_receives_actual_energy_coverage_when_supported(tmp_path, monkeypatch, supports_coverage):
    coverage = {"kwh": 0.001, "complete": False,
                "coverage": [{"uuid": "fixture-device", "seconds": 2, "fraction": 0.5}],
                "missing_intervals": [{"uuid": "fixture-device", "seconds": 2}],
                "missing_devices": []}
    calls = []

    class Monitor:
        def __init__(self, **kwargs):
            pass

        def start(self):
            pass

        def stop(self):
            return {"duration_seconds": 4, "energy": coverage}

    def modern(duration, usage, energy, config, *, energy_coverage):
        calls.append((duration, usage, energy, config, energy_coverage))
        return {"available": True, "coverage": energy_coverage}

    def legacy(duration, usage, energy, config):
        calls.append((duration, usage, energy, config))
        return {"available": True}

    monkeypatch.setattr(probe, "ResourceMonitor", Monitor)
    monkeypatch.setattr(probe, "compute_task_cost", modern if supports_coverage else legacy)
    with probe.measure_training(tmp_path / "report.json", cost_config={"currency": "USD"}) as measurement:
        measurement.usage = {"input_tokens": 12}
    expected = (4, {"input_tokens": 12}, 0.001, {"currency": "USD"})
    assert calls == ([expected + (coverage,)] if supports_coverage else [expected])
    assert measurement.report["cost"]["available"] is True


def test_cost_exception_is_sanitized_and_does_not_fail_training(tmp_path, monkeypatch):
    class Monitor:
        def __init__(self, **kwargs):
            pass

        def start(self):
            pass

        def stop(self):
            return {"duration_seconds": 1, "energy": {"kwh": None, "complete": False, "coverage": []}}

    def broken_cost(*args, **kwargs):
        raise ValueError("raw private cost configuration")

    monkeypatch.setattr(probe, "ResourceMonitor", Monitor)
    monkeypatch.setattr(probe, "compute_task_cost", broken_cost)
    with probe.measure_training(tmp_path / "report.json") as measurement:
        pass
    assert measurement.report["cost"] == {"available": False, "reason": "cost_calculation_unavailable"}
    assert "raw private" not in json.dumps(measurement.report)


@pytest.mark.parametrize("phase", ["serialization", "stdout"])
@pytest.mark.parametrize("trainer_fails", [False, True])
def test_emission_errors_preserve_training_outcome(monkeypatch, phase, trainer_fails):
    class Monitor:
        def __init__(self, **kwargs):
            pass

        def start(self):
            pass

        def stop(self):
            return {"duration_seconds": 1, "energy": {"kwh": None, "complete": False, "coverage": []}}

    class BrokenOutput:
        def write(self, text):
            raise OSError("private output error")

        def flush(self):
            pass

    monkeypatch.setattr(probe, "ResourceMonitor", Monitor)
    if phase == "stdout":
        monkeypatch.setattr(probe.sys, "stdout", BrokenOutput())
    metadata = {"unserializable": object()} if phase == "serialization" else {}
    measurement = probe.measure_training(metadata=metadata, cost_config={})
    original = TrainerFailure("original failure")

    def train():
        with measurement:
            if trainer_fails:
                raise original
        return 42

    if trainer_fails:
        with pytest.raises(TrainerFailure) as caught:
            train()
        assert caught.value is original
    else:
        assert train() == 42
    reason = "report_serialization_unavailable" if phase == "serialization" else "report_write_unavailable"
    assert measurement.report["reporting"] == {"available": False, "reasons": [reason]}


def test_actual_cost_api_preserves_partial_energy_coverage(tmp_path, monkeypatch):
    class Monitor:
        def __init__(self, **kwargs):
            pass

        def start(self):
            pass

        def stop(self):
            return {"duration_seconds": 4, "energy": {
                "kwh": 0.001, "complete": False, "scope": "GPU only fixture",
                "coverage": [{"uuid": "fixture-device", "seconds": 2, "fraction": 0.5}],
                "missing_devices": [], "missing_intervals": [{"uuid": "fixture-device", "seconds": 2}]}}

    monkeypatch.setattr(probe, "ResourceMonitor", Monitor)
    with probe.measure_training(tmp_path / "partial.json", cost_config={"currency": "USD", "electricity_per_kwh": 2}) as measurement:
        pass
    cost = measurement.report["cost"]
    assert cost["available"] is False
    assert cost["total"] is None
    assert cost["subtotal"] == 0.002
    assert "energy_coverage" in cost["missing_inputs"]
    assert cost["energy_coverage"]["complete"] is False
    assert measurement.report["reporting"]["available"] is True
