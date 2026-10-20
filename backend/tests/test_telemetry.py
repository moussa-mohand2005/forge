import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
import app.sandbox as sandbox
import app.telemetry as telemetry


def test_metrics_summary_aggregates_events(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    telemetry.record_inference("chat", "test-model", {"prompt_tokens": 10, "completion_tokens": 4}, 120, "completed")
    telemetry.record_inference("agent", "test-model", {"prompt_tokens": 6, "completion_tokens": 3}, 80, "truncated")

    summary = telemetry.metrics_summary()

    assert summary["events"] == 2
    assert summary["by_kind"] == {"chat": 1, "agent": 1}
    assert summary["prompt_tokens"] == 16
    assert summary["completion_tokens"] == 7
    assert summary["average_latency_ms"] == 100
    assert summary["success_rate"] == 0.5
    assert summary["by_kind_detail"]["chat"]["requests"] == 1
    assert summary["by_kind_detail"]["agent"]["average_latency_ms"] == 80
    assert summary["experiment_manifest"]["prompt_version"] is None
    assert summary["experiment_manifest"]["dataset_version"] is None
    assert summary['verified_provenance']['dataset']['reason'] == 'path_not_configured'


def test_metrics_endpoint_returns_summary(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    telemetry.record_inference("analysis", "test-model", {"prompt_tokens": 2, "completion_tokens": 1}, 25, "completed")

    response = TestClient(app).get("/api/metrics/summary")

    assert response.status_code == 200
    assert response.json()["events"] == 1


def test_metrics_summary_exposes_route_agent_and_tool_aggregates(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    telemetry.record_inference("agent", "test-model", {"prompt_tokens": 3, "completion_tokens": 2}, 30, "completed", route="/api/agents/run", agent_id="code-review")
    telemetry.record_inference("tool", "n/a", {}, 5, "failed", route="/api/tools/call", tool_name="sandbox.run")
    summary = telemetry.metrics_summary()
    assert summary["by_route"]["/api/agents/run"]["completed"] == 1
    assert summary["by_agent"]["code-review"]["requests"] == 1
    assert summary["by_tool"]["sandbox.run"]["success_rate"] == 0.0
