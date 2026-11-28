"""Exercise the Git/PR -> Review -> Tests -> Quality -> Docs -> deploy-assist path
on a throwaway test repository (checklist section 8, item 4).

Read-only, model-free stages (git inspect/review, CI plan, quality scan,
security audit, orchestrated workflow inspect, deploy plan) always run. The
model-backed stages (Review, Tests generation) and the Docker-backed stage
(generated-test execution) run only when the local model server and Docker are
available; otherwise they are recorded as "pending" with the reason, so the
same command produces a full run once those services are started.

Usage:
    python scripts/pr_flow_walkthrough.py --output docs/section8-pr-flow-<date>.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import app.git_ci as git_ci  # noqa: E402
import app.sandbox as sandbox  # noqa: E402
from app.git_ci import (  # noqa: E402
    CIPlanRequest, GitInspectRequest,
    build_ci_plan, build_git_review_context, inspect_git,
)
from app.quality import QualityScanRequest, scan_quality  # noqa: E402
from app.security_audit import SecurityAuditRequest, audit_security  # noqa: E402
from app.deploy import DeployPlanRequest, build_deploy_plan  # noqa: E402
from app.workflow import run_inspection_workflow  # noqa: E402
from app.schemas import AnalysisRequest, TestGenerationRequest  # noqa: E402
from app.llm_client import LLMUnavailableError, analyze_file, generate_tests  # noqa: E402
from app.model_status import model_status  # noqa: E402
from app.docker_sandbox import docker_readiness  # noqa: E402
from app.generated_tests import GeneratedTestRequest, run_generated_test  # noqa: E402


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def build_pr_repo(root: Path) -> Path:
    """A small service with a committed baseline plus an uncommitted change (the PR)."""
    repo = root / "demo-service"
    (repo / "tests").mkdir(parents=True)
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text(
        "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n", encoding="utf-8")
    (repo / "conftest.py").write_text("", encoding="utf-8")
    (repo / "requirements.txt").write_text("pytest\n", encoding="utf-8")
    (repo / "Dockerfile").write_text("FROM python:3.13-slim\nCMD [\"pytest\", \"-q\"]\n", encoding="utf-8")
    (repo / ".github" / "workflows" / "ci.yml").write_text(
        "name: ci\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n", encoding="utf-8")
    (repo / "README.md").write_text("# demo-service\n\nSample project for the Forge PR walkthrough.\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "forge-walkthrough@example.invalid")
    _git(repo, "config", "user.name", "Forge Walkthrough")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "baseline: add()")
    # The PR under review: a new divide() with a latent zero-division bug and
    # its test. The tracked diff is what the Review stage (and git review
    # context) sees; the unpinned pytest requirement is what the security audit
    # flags, so each stage has something concrete to report.
    (repo / "calc.py").write_text(
        "def add(a, b):\n    return a + b\n\n\ndef divide(a, b):\n    return a / b\n", encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text(
        "from calc import add, divide\n\n\ndef test_add():\n    assert add(2, 3) == 5\n\n\n"
        "def test_divide():\n    assert divide(6, 2) == 3\n", encoding="utf-8")
    return repo


def _summary(name: str, obj) -> dict:
    data = obj.model_dump() if hasattr(obj, "model_dump") else obj
    return {"stage": name, "status": "ran", "result": data}


async def _model_stage(name: str, coro) -> dict:
    try:
        result = await coro
        return {"stage": name, "status": "ran", "result": result}
    except LLMUnavailableError as error:
        return {"stage": name, "status": "pending", "reason": f"local model server unavailable: {error}"}


def run(workspace: str) -> dict:
    stages: list[dict] = []
    # --- model-free backbone ---
    for operation in ("status", "diff"):
        stages.append(_summary(f"git.inspect[{operation}]",
                               inspect_git(GitInspectRequest(workspace_path=workspace, operation=operation))))
    stages.append(_summary("git.review", build_git_review_context(workspace)))
    stages.append(_summary("ci.plan", build_ci_plan(CIPlanRequest(workspace_path=workspace))))
    stages.append(_summary("quality.scan", scan_quality(QualityScanRequest(workspace_path=workspace))))
    stages.append(_summary("security.audit", audit_security(SecurityAuditRequest(workspace_path=workspace))))
    stages.append({"stage": "workflows.inspect", "status": "ran",
                   "result": {"nodes": run_inspection_workflow(workspace).get("nodes", [])}})
    stages.append(_summary("deploy.plan", build_deploy_plan(DeployPlanRequest(workspace_path=workspace))))

    # --- model- and Docker-backed stages (run only when their service is up) ---
    calc = "calc.py"   # path as seen from the opened project, so imports are not mis-derived
    calc_content = (Path(sandbox.PROJECT_ROOT) / workspace / "calc.py").read_text(encoding="utf-8")
    probe = model_status()
    model_up = getattr(probe, "status", None) == "connected"
    if model_up:
        stages.append(asyncio.run(_model_stage(
            "review.analyze", analyze_file(AnalysisRequest(file_path=calc, file_content=calc_content)))))
        stages.append(asyncio.run(_model_stage(
            "tests.generate", generate_tests(TestGenerationRequest(
                file_path=calc, file_content=calc_content, test_kind="unit")))))
        from app.agents import AgentRequest
        from app.agent_service import run_agent
        stages.append(asyncio.run(_model_stage(
            "docs.generate", run_agent(AgentRequest(
                agent_id="documentation", task="Write concise developer documentation for this module.",
                file_path=calc, code=calc_content, language="python")))))
    else:
        for name in ("review.analyze", "tests.generate", "docs.generate"):
            stages.append({"stage": name, "status": "pending",
                           "reason": "local model server (llama-server) is not running"})
    stages.append({"stage": "tests.validate", "status": "pending",
                   "reason": "requires Docker; generated-test execution never falls back to the host"})
    return {"workspace": workspace, "stages": stages}


def validate_generated(report: dict, workspace: str, approved: bool) -> dict:
    """Docker phase: run the test the model generated earlier, inside the sandbox."""
    generated = next((s for s in report["stages"] if s["stage"] == "tests.generate"), None)
    stage = {"stage": "tests.validate"}
    if not generated or generated.get("status") != "ran":
        return {**stage, "status": "pending", "reason": "no generated test in the supplied report"}
    if not approved:
        return {**stage, "status": "pending", "reason": "human approval flag not given"}
    readiness = docker_readiness()
    if not readiness.get("ready"):
        return {**stage, "status": "pending", "reason": "Docker sandbox not ready", "readiness": readiness}
    request = GeneratedTestRequest(workspace_path=workspace, test_path="tests/test_generated.py",
                                   test_code=generated["result"]["test_code"], runner="pytest", approved=True)
    result = asyncio.run(run_generated_test(request))
    return {**stage, "status": "ran", "result": result.model_dump()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write the JSON report here")
    parser.add_argument("--validate-from", type=Path,
                        help="second phase: run the generated test from this earlier report in Docker")
    parser.add_argument("--approve-generated-test", action="store_true",
                        help="operator approval to execute the model-generated test in the Docker sandbox")
    args = parser.parse_args()

    if args.validate_from:
        report = json.loads(args.validate_from.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory(prefix="forge-pr-flow-") as raw:
            root = Path(raw)
            repo = build_pr_repo(root)
            git_ci.PROJECT_ROOT = root
            sandbox.PROJECT_ROOT = root
            stage = validate_generated(report, repo.relative_to(root).as_posix(), args.approve_generated_test)
        report["stages"] = [s for s in report["stages"] if s["stage"] != "tests.validate"] + [stage]
        print("tests.validate:", stage["status"], stage.get("reason", ""))
        (args.output or args.validate_from).write_text(
            json.dumps(report, indent=2, default=str), encoding="utf-8")
        return 0

    with tempfile.TemporaryDirectory(prefix="forge-pr-flow-") as raw:
        root = Path(raw)
        repo = build_pr_repo(root)
        git_ci.PROJECT_ROOT = root
        sandbox.PROJECT_ROOT = root
        report = run(repo.relative_to(root).as_posix())

    print(f"{'stage':<20} status")
    print("-" * 34)
    for stage in report["stages"]:
        print(f"{stage['stage']:<20} {stage['status']}")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        print(f"\nReport written to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
