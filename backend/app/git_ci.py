"""Read-only Git inspection and deterministic CI-plan discovery."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.sandbox import PROJECT_ROOT, _resolve_workspace, _safe_environment, workspace_display_path
from app.security import redact_sensitive_text
from app.agents import AgentResult


class GitInspectRequest(BaseModel):
    workspace_path: str = Field(min_length=1, max_length=1_000)
    operation: Literal["status", "diff", "log"]


class GitInspectResult(BaseModel):
    operation: str
    status: Literal["completed", "failed"]
    exit_code: int
    output: str = ""
    error: str = ""
    duration_ms: int
    command: list[str]
    workspace_path: str
    mutating: Literal[False] = False


class GitReviewContext(BaseModel):
    available: bool
    status: str = ""
    diff: str = ""
    warnings: list[str] = Field(default_factory=list)


class CIPlanRequest(BaseModel):
    workspace_path: str = Field(min_length=1, max_length=1_000)


class CIPlanResult(BaseModel):
    status: Literal["completed", "failed"]
    checks: list[list[str]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    workspace_path: str
    mutating: Literal[False] = False


class GitReviewRequest(BaseModel):
    workspace_path: str = Field(min_length=1, max_length=1_000)
    task: str = Field(
        default="Review the current Git diff for correctness, security, regressions, and missing tests.",
        min_length=1,
        max_length=12_000,
    )


class GitReviewResult(BaseModel):
    status: Literal["completed", "no_changes", "git_unavailable"]
    workspace_path: str
    git_available: bool
    git_status: str = ""
    warnings: list[str] = Field(default_factory=list)
    changed_lines: dict[str, list[int]] = Field(default_factory=dict)
    review: AgentResult | None = None


def changed_lines_from_diff(diff: str) -> dict[str, list[int]]:
    """Return added-side lines from a unified diff for review-link validation."""
    result: dict[str, list[int]] = {}
    path: str | None = None
    new_line: int | None = None
    for line in diff.splitlines():
        if line.startswith('diff --git '):
            path, new_line = None, None
        elif line.startswith('+++ b/'):
            path, new_line = line[6:], None
            result.setdefault(path, [])
        elif line.startswith('+++ /dev/null'):
            path, new_line = None, None
        elif line.startswith('@@ '):
            match = re.match(r'^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@', line)
            new_line = int(match.group(1)) if match and path else None
        elif path and new_line is not None:
            if line.startswith('+') and not line.startswith('+++'):
                result[path].append(new_line)
                new_line += 1
            elif line.startswith(' '):
                new_line += 1
    return result


GIT_COMMANDS: dict[str, list[str]] = {
    "status": ["git", "status", "--short", "--branch"],
    "diff": ["git", "diff", "--no-ext-diff", "--"],
    "log": ["git", "log", "-n", "20", "--oneline", "--decorate", "--no-renames"],
}


def _audit(operation: str, result: GitInspectResult | CIPlanResult) -> None:
    audit_dir = PROJECT_ROOT / "backend" / "runtime" / "audit"
    audit_dir.mkdir(parents=True, exist_ok=True)
    with (audit_dir / "git-ci.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"timestamp": time.time(), "operation": operation, **result.model_dump()}) + "\n")


def inspect_git(request: GitInspectRequest) -> GitInspectResult:
    workspace = _resolve_workspace(request.workspace_path)
    command = GIT_COMMANDS[request.operation]
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            command,
            cwd=workspace,
            env=_safe_environment(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            shell=False,
            check=False,
        )
        exit_code = completed.returncode
        output = completed.stdout
        error = completed.stderr
    except FileNotFoundError:
        exit_code = 127
        output = ""
        error = "Git executable was not found on this computer."
    except subprocess.TimeoutExpired:
        exit_code = 124
        output = ""
        error = "Git inspection timed out after 30 seconds."
    except OSError as exc:
        exit_code = 1
        output = ""
        error = f"Git inspection could not start: {exc}"
    result = GitInspectResult(
        operation=request.operation,
        status="completed" if exit_code == 0 else "failed",
        exit_code=exit_code,
        output=redact_sensitive_text(output)[:50_000],
        error=redact_sensitive_text(error)[:10_000],
        duration_ms=round((time.perf_counter() - started) * 1000),
        command=command,
        workspace_path=workspace_display_path(workspace),
    )
    _audit(f"git.{request.operation}", result)
    return result


def build_git_review_context(workspace_path: str) -> GitReviewContext:
    workspace = _resolve_workspace(workspace_path)
    if not (workspace / ".git").exists():
        return GitReviewContext(available=False, warnings=["Git repository not detected"])
    status = inspect_git(GitInspectRequest(workspace_path=workspace_path, operation="status"))
    diff = inspect_git(GitInspectRequest(workspace_path=workspace_path, operation="diff"))
    warnings: list[str] = []
    if status.status != "completed":
        warnings.append("Git status could not be read")
    if diff.status != "completed":
        warnings.append("Git diff could not be read")
    return GitReviewContext(available=True, status=status.output[:10_000], diff=diff.output[:50_000], warnings=warnings)


def build_ci_plan(request: CIPlanRequest) -> CIPlanResult:
    workspace = _resolve_workspace(request.workspace_path)
    checks: list[list[str]] = []
    warnings: list[str] = []

    package_path = workspace / "package.json"
    package_lock = workspace / "package-lock.json"
    if package_path.is_file():
        try:
            package = json.loads(package_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            warnings.append("package.json could not be parsed")
        else:
            scripts = package.get("scripts", {})
            if isinstance(scripts, dict) and isinstance(scripts.get("test"), str):
                checks.append(["npm", "test"])
            if isinstance(scripts, dict) and isinstance(scripts.get("lint"), str):
                checks.append(["npm", "run", "lint"])
            if isinstance(scripts, dict) and isinstance(scripts.get("build"), str):
                checks.append(["npm", "run", "build"])
        if not package_lock.exists():
            warnings.append("package-lock.json is missing; npm install is not proposed automatically")

    if (workspace / "pyproject.toml").is_file() or (workspace / "requirements.txt").is_file():
        if (workspace / "tests").is_dir() or (workspace / "test").is_dir():
            checks.append(["pytest", "-q"])

    if not checks:
        warnings.append("No supported test, lint, or build script was detected")

    result = CIPlanResult(
        status="completed",
        checks=checks,
        warnings=warnings,
        workspace_path=workspace_display_path(workspace),
    )
    _audit("ci.plan", result)
    return result
