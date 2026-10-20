"""Read-only release gate for the platform before fine-tuning."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _json_status(path: Path, expected: str) -> bool:
    if not path.is_file():
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(payload, dict):
        return False
    if payload.get("status") == expected:
        return True
    return payload.get("artifacts", {}).get("documentation_integrity", {}).get("status") == expected


def build_release_readiness(root: Path) -> dict[str, Any]:
    root = root.resolve()
    checks = {
        "backend_application": (root / "backend" / "app" / "main.py").is_file(),
        "frontend_build": (root / "frontend" / "dist" / "index.html").is_file(),
        "ci_workflow": (root / ".github" / "workflows" / "ci.yml").is_file(),
        "security_smoke": _json_status(root / "benchmarks" / "results" / "security-smoke.json", "passed"),
        "documentation_integrity": _json_status(root / "docs" / "project-report.json", "passed"),
        "project_report": (root / "docs" / "project-report.md").is_file(),
        "sandbox_policy": (root / "backend" / "app" / "docker_sandbox.py").is_file(),
        "dataset_registry": (root / "datasets" / "manifest.json").is_file(),
    }
    blockers: list[str] = []
    if not checks["security_smoke"]:
        blockers.append("security smoke artifact is missing or failed")
    if not checks["documentation_integrity"]:
        blockers.append("project report does not record passed documentation integrity")
    return {
        "status": "ready_for_finetuning" if all(checks.values()) else "not_ready",
        "checks": checks,
        "blockers": blockers,
        "training": {"status": "deferred", "fine_tuning_run": False},
        "external_followups": [
            "Docker Linux engine is required for strong container isolation.",
            "GitHub publication requires an explicitly configured remote and credentials.",
        ],
    }
