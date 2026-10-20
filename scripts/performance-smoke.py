"""Measure deterministic local pipeline latency without model or browser calls."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import app.sandbox as sandbox  # noqa: E402
import app.git_ci as git_ci  # noqa: E402
from app.main import app  # noqa: E402


def _percentile(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, round((percentile / 100) * (len(ordered) - 1))))
    return ordered[index]


def run(iterations: int = 5) -> dict[str, object]:
    if iterations <= 0:
        raise ValueError("iterations must be positive")
    with tempfile.TemporaryDirectory(prefix="forge-performance-") as directory:
        root = Path(directory)
        project = root / "project"
        (project / "src").mkdir(parents=True)
        (project / "tests").mkdir()
        (project / "src" / "app.py").write_text("def answer():\n    return 42\n", encoding="utf-8")
        (project / "tests" / "test_app.py").write_text("def test_answer():\n    assert True\n", encoding="utf-8")
        (project / "package.json").write_text('{"scripts":{"test":"pytest"}}', encoding="utf-8")

        previous_root = sandbox.PROJECT_ROOT
        previous_git_root = git_ci.PROJECT_ROOT
        sandbox.PROJECT_ROOT = root
        git_ci.PROJECT_ROOT = root
        try:
            client = TestClient(app)
            operations = {
                "ci_plan": ("/api/ci/plan", {"workspace_path": "project"}),
                "quality_scan": ("/api/quality/scan", {"workspace_path": "project"}),
                "security_audit": ("/api/security/audit", {"workspace_path": "project"}),
                "project_manifest": ("/api/project/manifest", {"workspace_path": "project"}),
            }
            samples: dict[str, list[float]] = {name: [] for name in operations}
            for _ in range(iterations):
                for name, (path, payload) in operations.items():
                    started = time.perf_counter()
                    response = client.post(path, json=payload)
                    elapsed_ms = (time.perf_counter() - started) * 1000
                    if response.status_code != 200:
                        raise RuntimeError(f"{name} returned HTTP {response.status_code}")
                    samples[name].append(elapsed_ms)
        finally:
            sandbox.PROJECT_ROOT = previous_root
            git_ci.PROJECT_ROOT = previous_git_root

    metrics = {
        name: {
            "iterations": len(values),
            "p50_ms": round(statistics.median(values), 2),
            "p95_ms": round(_percentile(values, 95), 2),
            "max_ms": round(max(values), 2),
        }
        for name, values in samples.items()
    }
    return {"status": "passed", "model_calls": False, "browser_used": False, "metrics": metrics}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=5)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    payload = json.dumps(run(args.iterations), indent=2)
    print(payload)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
