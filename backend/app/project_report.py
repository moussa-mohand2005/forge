"""Build a local, reproducible project-status report without model calls."""

from __future__ import annotations

import json
import importlib.util
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.release_readiness import build_release_readiness


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _benchmark_summary(report: dict[str, Any] | None) -> dict[str, Any] | None:
    if not report or report.get("mode") != "real-inference":
        return None
    agents = report.get("agents", {})
    if not isinstance(agents, dict):
        return None
    successful = sum(int(item.get("successful", 0)) for item in agents.values() if isinstance(item, dict))
    samples = sum(int(item.get("samples", 0)) for item in agents.values() if isinstance(item, dict))
    truncated = sum(int(item.get("truncated", 0)) for item in agents.values() if isinstance(item, dict))
    return {
        "agents": len(agents),
        "samples": samples,
        "successful": successful,
        "truncated": truncated,
        "non_empty_rate": round(successful / samples, 4) if samples else 0.0,
    }


def _documentation_summary(root: Path) -> dict[str, Any]:
    checker_path = root / "scripts" / "check-doc-links.py"
    if not checker_path.is_file():
        return {"status": "not_run", "errors": 0}
    spec = importlib.util.spec_from_file_location("forge_doc_checker", checker_path)
    if spec is None or spec.loader is None:
        return {"status": "not_run", "errors": 1}
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    errors = module.check_documents(root)
    return {"status": "passed" if not errors else "failed", "errors": len(errors)}


def build_project_report(root: Path, telemetry: dict[str, Any] | None = None) -> dict[str, Any]:
    coverage = _read_json(root / "benchmarks/results/backend-coverage.json") or {}
    totals = coverage.get("totals", {}) if isinstance(coverage.get("totals"), dict) else {}
    baseline = _benchmark_summary(_read_json(root / "backend/benchmark-baseline-final.json"))
    comparison = _read_json(root / "benchmarks/results/benchmark-comparison.json")
    security_smoke = _read_json(root / "benchmarks/results/security-smoke.json")
    security_status = security_smoke.get("status", "unknown") if security_smoke else "not_run"
    security_checks = security_smoke.get("checks", {}) if security_smoke else {}
    readiness = build_release_readiness(root)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "artifacts": {
            "backend_coverage_percent": totals.get("percent_covered"),
            "real_training_verifier": (root / "training/verify_real_corpus.py").is_file(),
            "docker_policy": (root / "backend/app/docker_sandbox.py").is_file(),
            "security_smoke": {
                "status": security_status,
                "checks": len(security_checks) if isinstance(security_checks, dict) else 0,
            },
            "documentation_integrity": _documentation_summary(root),
            "release_readiness": {
                "status": readiness["status"],
                "checks": sum(bool(value) for value in readiness["checks"].values()),
                "total_checks": len(readiness["checks"]),
            },
        },
        "benchmarks": {
            "pre_finetuning": baseline,
            "comparison_available": comparison is not None,
        },
        "telemetry": telemetry or {"events": 0, "success_rate": 0.0},
        "verification": {
            "browser_used": False,
            "model_calls": False,
            "training_touched": False,
        },
    }


def render_markdown(report: dict[str, Any]) -> str:
    artifacts = report.get("artifacts", {})
    benchmark = report.get("benchmarks", {}).get("pre_finetuning") or {}
    telemetry = report.get("telemetry", {})
    coverage = artifacts.get("backend_coverage_percent")
    coverage_text = f"{coverage}%" if coverage is not None else "not available"
    security_smoke = artifacts.get("security_smoke", {})
    documentation = artifacts.get("documentation_integrity", {})
    readiness = artifacts.get("release_readiness", {})
    return "\n".join([
        "# Forge Project Report",
        "",
        f"Generated: `{report.get('generated_at', 'unknown')}`",
        "",
        "## Verified artifacts",
        "",
        f"- Backend coverage: {coverage_text}",
        f"- Pre-fine-tuning agents: {benchmark.get('agents', 0)}",
        f"- Pre-fine-tuning samples: {benchmark.get('samples', 0)}",
        f"- Pre-fine-tuning non-empty rate: {benchmark.get('non_empty_rate', 0.0)}",
        f"- Telemetry events: {telemetry.get('events', 0)}",
        f"- Telemetry success rate: {telemetry.get('success_rate', 0.0)}",
        f"- Security smoke: {security_smoke.get('status', 'not reported')} ({security_smoke.get('checks', 0)} checks)",
        f"- Documentation integrity: {documentation.get('status', 'not reported')} ({documentation.get('errors', 0)} errors)",
        f"- Platform release readiness: {readiness.get('status', 'not reported')} ({readiness.get('checks', 0)}/{readiness.get('total_checks', 0)} checks)",
        "",
        "## Scope boundaries",
        "",
        "- This report makes no semantic-quality claim for model outputs.",
        "- No browser automation, model calls, or training jobs are run by the report generator.",
        "- Docker isolation remains dependent on Docker Desktop Linux engine availability.",
        "",
    ])
