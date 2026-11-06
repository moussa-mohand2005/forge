"""Constrained local test runner for Forge.

This is a local safety boundary, not a VM or container. It never invokes a
shell, only permits a small command allowlist, confines the working directory
to the selected local project folder, limits time/output, and records an audit
line.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator
from app.security import redact_sensitive_text


PROJECT_ROOT = Path(os.getenv("FORGE_WORKSPACE_ROOT", Path(__file__).resolve().parents[2])).resolve()
AUDIT_DIR = PROJECT_ROOT / "backend" / "runtime" / "audit"
AUDIT_FILE = AUDIT_DIR / "sandbox.jsonl"
MAX_COMMAND_ITEMS = 12
MAX_TIMEOUT_SECONDS = 120
MAX_OUTPUT_CHARS = 50_000
MAX_FAILURE_DETAILS = 20
MAX_FAILURE_DETAIL_CHARS = 500
SHELL_META = re.compile(r"[;&|<>$`(){}\r\n]")
SECRET_KEY = re.compile(r"(token|key|secret|password|passwd|credential|api|aws|azure|github|openai|huggingface)", re.I)


def _safe_test_selector(value: str) -> bool:
    path = PurePosixPath(value)
    return (
        not path.is_absolute()
        and "\\" not in value
        and not any(part in {"", ".", ".."} for part in path.parts)
        and value.lower().endswith((".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx", ".py"))
    )


class SandboxRequest(BaseModel):
    workspace_path: str = Field(default=".", min_length=1, max_length=1_000)
    command: list[str] = Field(min_length=1, max_length=MAX_COMMAND_ITEMS)
    timeout_seconds: int = Field(default=60, ge=1, le=MAX_TIMEOUT_SECONDS)
    max_output_chars: int = Field(default=20_000, ge=1_000, le=MAX_OUTPUT_CHARS)
    approved: bool = False

    @field_validator("command")
    @classmethod
    def validate_command(cls, value: list[str]) -> list[str]:
        if any(not isinstance(item, str) or not item.strip() for item in value):
            raise ValueError("Command items must be non-empty strings")
        executable = Path(value[0]).name.lower()
        if executable not in {"pytest", "pytest.exe", "npm", "npm.cmd", "npx", "npx.cmd"}:
            raise ValueError("Only pytest and npm test commands are allowed")

        if any(SHELL_META.search(item) for item in value):
            raise ValueError("Shell syntax is not allowed")

        if executable.startswith("npm") or executable.startswith("npx"):
            allowed_scripts = {"test", "build", "lint", "typecheck"}
            if value[1:] == ["test"]:
                return value
            if value[1] == "test" and len(value) >= 5 and value[2:4] == ["--", "--run"] and _safe_test_selector(value[4]) and all(item == "--coverage" for item in value[5:]):
                return value
            if len(value) != 3 or value[1] != "run" or value[2] not in allowed_scripts:
                raise ValueError("Only npm test/build/lint/typecheck commands are allowed")
        return value

    @field_validator("workspace_path")
    @classmethod
    def validate_workspace_path(cls, value: str) -> str:
        if "\x00" in value or any(part == ".." for part in Path(value).parts):
            raise ValueError("Workspace path must remain inside the project root")
        return value


class SandboxResult(BaseModel):
    run_id: str
    status: Literal["completed", "failed", "timed_out", "rejected"]
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    duration_ms: int = 0
    command: list[str]
    workspace_path: str
    test_summary: dict[str, int] = Field(default_factory=dict)
    failure_details: list[str] = Field(default_factory=list)


def summarize_test_output(output: str) -> dict[str, int]:
    """Extract common pytest/Vitest result counts without changing raw output."""
    summary: dict[str, int] = {}
    for label in ("passed", "failed", "skipped", "xfailed", "xpassed"):
        matches = re.findall(rf"\b(\d+)\s+{label}\b", output, flags=re.IGNORECASE)
        if matches:
            summary[label] = max(int(value) for value in matches)
    return summary


def extract_failure_details(output: str) -> list[str]:
    """Extract bounded, redacted failure identifiers from common test output."""
    details: list[str] = []
    pattern = re.compile(r"^\s*(?:FAILED\s+|FAIL\s+|[×✗]\s+)(.+?)\s*$", re.MULTILINE)
    for match in pattern.finditer(output):
        detail = redact_sensitive_text(match.group(1).strip())[:MAX_FAILURE_DETAIL_CHARS]
        if detail and detail not in details:
            details.append(detail)
        if len(details) >= MAX_FAILURE_DETAILS:
            break
    return details


def sandbox_policy() -> dict[str, object]:
    return {
        "project_root": str(PROJECT_ROOT),
        "allowed_executables": ["pytest", "npm test", "npm run test", "npm run build", "npm run lint", "npm run typecheck"],
        "shell": False,
        "network_isolation": False,
        "timeout_seconds_max": MAX_TIMEOUT_SECONDS,
        "output_chars_max": MAX_OUTPUT_CHARS,
        "audit_file": str(AUDIT_FILE),
        "approval_required": True,
    }


def _resolve_workspace(value: str) -> Path:
    try:
        raw = Path(value).expanduser()
        if raw.is_symlink() or (hasattr(raw, "is_junction") and raw.is_junction()):
            raise ValueError("Workspace links are not supported")
        if not raw.is_absolute() and any(part == ".." for part in raw.parts):
            raise ValueError("Workspace path must remain inside the project root")
        candidate = (PROJECT_ROOT / raw).resolve(strict=True) if not raw.is_absolute() else raw.resolve(strict=True)
        if not candidate.is_dir():
            raise ValueError("Workspace directory is not a supported project folder")
        return candidate
    except (OSError, RuntimeError, ValueError) as error:
        raise ValueError("Workspace directory does not exist or is inaccessible") from error


def workspace_display_path(workspace: Path) -> str:
    try:
        return str(workspace.relative_to(PROJECT_ROOT)) or "."
    except ValueError:
        return str(workspace)


def _safe_environment() -> dict[str, str]:
    result: dict[str, str] = {}
    for key, value in os.environ.items():
        if SECRET_KEY.search(key):
            continue
        if key.upper() in {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "APPDATA", "LOCALAPPDATA"}:
            result[key] = value
    # Disable .pyc writing: this runner is used iteratively (edit a file, then
    # re-run the tests). Timestamp-based bytecode caches have a one-second mtime
    # resolution, so a same-size edit applied within the same second as the
    # previous run would be masked by a stale .pyc and the retest would execute
    # the old source. Always running from source keeps re-runs correct.
    result.update({"CI": "true", "NO_COLOR": "1", "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    return result


def _terminate_process(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def _prepare_command(command: list[str]) -> list[str]:
    executable = Path(command[0]).name.lower()
    if executable in {"pytest", "pytest.exe"} and shutil.which(command[0]) is None:
        return [sys.executable, "-m", "pytest", *command[1:]]
    if executable in {"npm", "npm.cmd", "npx", "npx.cmd"}:
        node = shutil.which("node")
        if node:
            cli_name = "npm-cli.js" if executable.startswith("npm") else "npx-cli.js"
            cli = Path(node).resolve().parent / "node_modules" / "npm" / "bin" / cli_name
            if cli.is_file():
                return [node, str(cli), *command[1:]]
    return command


def _append_audit(result: SandboxResult) -> None:
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **result.model_dump(),
    }
    with AUDIT_FILE.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False) + "\n")


def record_rejected_request(request: SandboxRequest, reason: str) -> SandboxResult:
    result = SandboxResult(
        run_id=uuid.uuid4().hex,
        status="rejected",
        stderr=reason,
        command=request.command,
        workspace_path=request.workspace_path,
    )
    _append_audit(result)
    return result


def _run_sync(request: SandboxRequest) -> SandboxResult:
    run_id = uuid.uuid4().hex
    try:
        workspace = _resolve_workspace(request.workspace_path)
    except ValueError as error:
        result = SandboxResult(run_id=run_id, status="rejected", stderr=str(error), command=request.command, workspace_path=request.workspace_path)
        _append_audit(result)
        return result

    started = time.perf_counter()
    creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        process = subprocess.Popen(
            _prepare_command(request.command),
            cwd=workspace,
            env=_safe_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            creationflags=creationflags,
        )
    except OSError as error:
        result = SandboxResult(
            run_id=run_id,
            status="failed",
            stderr=f"Sandbox could not start the command: {error}",
            duration_ms=round((time.perf_counter() - started) * 1000),
            command=request.command,
            workspace_path=workspace_display_path(workspace),
        )
        _append_audit(result)
        return result
    try:
        stdout, stderr = process.communicate(timeout=request.timeout_seconds)
        status: Literal["completed", "failed"] = "completed" if process.returncode == 0 else "failed"
    except subprocess.TimeoutExpired as error:
        _terminate_process(process)
        stdout, stderr = process.communicate()
        stdout = stdout or error.stdout or ""
        stderr = stderr or error.stderr or ""
        status = "timed_out"

    limit = request.max_output_chars
    result = SandboxResult(
        run_id=run_id,
        status=status,
        exit_code=process.returncode,
        stdout=redact_sensitive_text(stdout or "")[:limit],
        stderr=redact_sensitive_text(stderr or "")[:limit],
        duration_ms=round((time.perf_counter() - started) * 1000),
        command=request.command,
        workspace_path=workspace_display_path(workspace),
        test_summary=summarize_test_output(f"{stdout or ''}\n{stderr or ''}"),
        failure_details=extract_failure_details(f"{stdout or ''}\n{stderr or ''}"),
    )
    _append_audit(result)
    return result


async def run_sandbox(request: SandboxRequest) -> SandboxResult:
    return await asyncio.to_thread(_run_sync, request)
