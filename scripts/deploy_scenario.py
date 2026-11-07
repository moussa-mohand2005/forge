"""Exercise the read-only deploy-assist planner on representative project shapes
(checklist section 8, item 5).

No build, push, or publish command is ever run: build_deploy_plan only inspects
the workspace and returns targets, checks, proposed commands, warnings and the
mandatory human-approval gate. This driver builds throwaway fixtures covering
the shapes the planner recognises and records the plan it produces for each, as
evidence for the documented deploy-assist scenario.

Usage:
    python scripts/deploy_scenario.py --output docs/section8-deploy-scenario-<date>.json
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import app.sandbox as sandbox  # noqa: E402
from app.deploy import DeployPlanRequest, build_deploy_plan  # noqa: E402


def build_fixtures(root: Path) -> list[str]:
    """Create one directory per deployable shape; return their workspace paths."""
    cases: list[str] = []

    node = root / "node-web-app"
    node.mkdir()
    (node / "package.json").write_text(json.dumps(
        {"name": "web", "scripts": {"test": "vitest run", "build": "vite build", "start": "node server.js"}}),
        encoding="utf-8")
    (node / "Dockerfile").write_text("FROM node:22-slim\nCMD [\"npm\", \"start\"]\n", encoding="utf-8")
    (node / ".github" / "workflows").mkdir(parents=True)
    (node / ".github" / "workflows" / "ci.yml").write_text("name: ci\non: [push]\n", encoding="utf-8")
    cases.append("node-web-app")

    svc = root / "python-service"
    (svc).mkdir()
    (svc / "Dockerfile").write_text("FROM python:3.13-slim\nCMD [\"uvicorn\", \"app:app\"]\n", encoding="utf-8")
    (svc / "docker-compose.yml").write_text("services:\n  api:\n    build: .\n", encoding="utf-8")
    cases.append("python-service")

    lib = root / "library-no-deploy"
    lib.mkdir()
    (lib / "pyproject.toml").write_text("[project]\nname = \"lib\"\n", encoding="utf-8")
    cases.append("library-no-deploy")

    return cases


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write the JSON report here")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="forge-deploy-") as raw:
        root = Path(raw)
        cases = build_fixtures(root)
        sandbox.PROJECT_ROOT = root
        report = {"scenarios": []}
        for workspace in cases:
            plan = build_deploy_plan(DeployPlanRequest(workspace_path=workspace)).model_dump()
            report["scenarios"].append({"workspace": workspace, "plan": plan})

    for item in report["scenarios"]:
        plan = item["plan"]
        print(f"{item['workspace']:<18} targets={plan['targets']} "
              f"proposed={len(plan['proposed_commands'])} approval_required={plan['approval_required']}")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\nReport written to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
