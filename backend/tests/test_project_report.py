import json
from pathlib import Path
from fastapi.testclient import TestClient

from app.main import app
from app.project_report import build_project_report, render_markdown


def test_project_report_collects_existing_artifacts(tmp_path: Path):
    (tmp_path / "benchmarks/results").mkdir(parents=True)
    (tmp_path / "benchmarks/results/backend-coverage.json").write_text(
        json.dumps({"totals": {"percent_covered": 87.0}}), encoding="utf-8"
    )
    (tmp_path / "backend/benchmark-baseline-final.json").parent.mkdir(parents=True)
    (tmp_path / "backend/benchmark-baseline-final.json").write_text(
        json.dumps({"mode": "real-inference", "agents": {
            "code-analysis": {"samples": 10, "successful": 10, "truncated": 0,
                "non_empty_rate": 1.0, "mean_reference_lexical_overlap": 0.2,
                "mean_task_signal_score": 0.4, "mean_seconds": 1.0, "errors": []}
        }}), encoding="utf-8"
    )
    (tmp_path / "benchmarks/results/security-smoke.json").write_text(
        json.dumps({"status": "passed", "checks": {"mcp_approval_required": True}}), encoding="utf-8"
    )

    report = build_project_report(tmp_path, {"events": 2, "success_rate": 1.0})

    assert report["artifacts"]["backend_coverage_percent"] == 87.0
    assert report["benchmarks"]["pre_finetuning"]["agents"] == 1
    assert report["artifacts"]["security_smoke"]["status"] == "passed"
    assert report["artifacts"]["documentation_integrity"]["status"] == "not_run"
    assert report["telemetry"] == {"events": 2, "success_rate": 1.0}


def test_project_report_markdown_is_human_readable():
    markdown = render_markdown({
        "generated_at": "2026-09-20T00:00:00+00:00",
        "artifacts": {"backend_coverage_percent": 87.0},
        "benchmarks": {"pre_finetuning": {"agents": 6}},
        "telemetry": {"events": 3, "success_rate": 0.6667},
    })

    assert "# Forge Project Report" in markdown
    assert "Backend coverage: 87.0%" in markdown
    assert "Pre-fine-tuning agents: 6" in markdown


def test_project_report_route_returns_read_only_snapshot():
    response = TestClient(app).get("/api/project/report")

    assert response.status_code == 200
    body = response.json()
    assert "generated_at" in body
    assert body["verification"]["training_touched"] is False
    assert "telemetry" in body
