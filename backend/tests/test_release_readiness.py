import json
from pathlib import Path

from app.release_readiness import build_release_readiness


def test_release_gate_reports_ready_platform_and_deferred_training(tmp_path: Path):
    (tmp_path / "backend/app").mkdir(parents=True)
    (tmp_path / "frontend/dist").mkdir(parents=True)
    (tmp_path / ".github/workflows").mkdir(parents=True)
    (tmp_path / "benchmarks/results").mkdir(parents=True)
    (tmp_path / "docs").mkdir()
    (tmp_path / "datasets").mkdir()
    for path in (
        "backend/app/main.py",
        "backend/app/docker_sandbox.py",
        "frontend/dist/index.html",
        ".github/workflows/ci.yml",
        "docs/project-report.md",
        "datasets/manifest.json",
    ):
        (tmp_path / path).write_text("ok", encoding="utf-8")
    (tmp_path / "benchmarks/results/security-smoke.json").write_text(json.dumps({"status": "passed"}), encoding="utf-8")
    (tmp_path / "docs/project-report.json").write_text(
        json.dumps({"artifacts": {"documentation_integrity": {"status": "passed"}}}), encoding="utf-8"
    )

    result = build_release_readiness(tmp_path)

    assert result["status"] == "ready_for_finetuning"
    assert result["training"]["fine_tuning_run"] is False
    assert result["blockers"] == []


def test_release_gate_reports_missing_platform_artifacts(tmp_path: Path):
    result = build_release_readiness(tmp_path)

    assert result["status"] == "not_ready"
    assert result["blockers"]
