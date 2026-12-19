"""Optional Docker-backed runner with fail-closed strong isolation defaults."""

from __future__ import annotations

import os
import asyncio
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from pydantic import Field, field_validator, model_validator

from app.sandbox import (
    PROJECT_ROOT,
    SandboxRequest,
    SandboxResult,
    _append_audit,
    _resolve_workspace,
    _safe_environment,
    extract_failure_details,
    summarize_test_output,
    workspace_display_path,
)
from app.security import redact_sensitive_text
from app.container_process import run_bounded


class DockerSandboxRequest(SandboxRequest):
    approved: bool = False
    image: str | None = Field(default=None, max_length=200)
    memory_mb: int = Field(default=1024, ge=256, le=4096)
    cpu_limit: float = Field(default=1.0, gt=0.0, le=4.0)

    @field_validator("image")
    @classmethod
    def safe_image(cls, value: str) -> str:
        if not re.fullmatch(r'[a-z0-9][a-z0-9._:@-]*', value):
            raise ValueError("Docker image must be a simple image reference")
        return value

    @model_validator(mode="after")
    def select_default_image(self) -> "DockerSandboxRequest":
        if self.image is None:
            default = "forge-sandbox-node:latest" if self.command[0].lower().startswith(("npm", "npx")) else "forge-sandbox-python:latest"
            self.image = os.getenv("FORGE_DOCKER_SANDBOX_IMAGE", default)
        self.safe_image(self.image)
        return self


def docker_policy() -> dict[str, object]:
    return {
        "network": "none",
        "cap_drop": "ALL",
        "no_new_privileges": True,
        "read_only_root": True,
        "workspace_mount": "read_only",
        "tmpfs": "/tmp:rw,noexec,nosuid,size=64m",
        "node_config_cache_tmpfs": "/opt/forge/node_modules/.vite-temp:rw,noexec,nosuid,size=32m,mode=1777",
        "pids_limit": 128,
        "user": "65534:65534",
        "swap": "disabled_by_equal_memory_and_swap_limits",
        "memory_mb_default": 1024,
        "cpu_default": 1.0,
        "requires_approval": True,
        "fail_closed_when_unavailable": True,
    }


def build_docker_command(
    workspace: Path,
    command: list[str],
    image: str,
    memory_mb: int,
    cpu_limit: float,
    container_name: str,
) -> list[str]:
    container_command = ["python", "-m", "pytest", *command[1:]] if command[0].lower().startswith("pytest") else command
    if command[0].lower().startswith(("npm", "npx")) and "--coverage" in command:
        # Vitest's default /workspace/coverage conflicts with the read-only mount.
        container_command = [*container_command, "--coverage.reportsDirectory=/tmp/forge-coverage"]
    node_cache = ['--tmpfs', '/opt/forge/node_modules/.vite-temp:rw,noexec,nosuid,size=32m,mode=1777'] if command[0].lower().startswith(('npm', 'npx')) else []
    return [
        "docker", "run", "--rm",
        "--name", container_name,
        "--pull=never",
        "--user=65534:65534",
        "--network=none",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=128",
        f"--memory={memory_mb}m",
        f"--memory-swap={memory_mb}m",
        f"--cpus={cpu_limit}",
        "--read-only",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
        "--env", "HOME=/tmp",
        "--env", "NO_COLOR=1",
        "--env", "FORCE_COLOR=0",
        "--env", "COVERAGE_FILE=/tmp/.coverage",
        "--env", "PYTEST_ADDOPTS=-p no:cacheprovider",
        "--mount", f"type=bind,src={workspace},dst=/workspace,readonly",
        "--workdir", "/workspace",
        *node_cache,
        image,
        *container_command,
    ]


def docker_readiness(image: str | None = None) -> dict[str, object]:
    client = shutil.which("docker")
    if client is None:
        return {"ready": False, "reason": "docker_client_missing"}
    try:
        info = subprocess.run(
            [client, "info", "--format", "{{.ServerVersion}}"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            env=_safe_environment(),
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"ready": False, "reason": "docker_probe_timeout"}
    except OSError as error:
        return {"ready": False, "reason": "docker_probe_error", "error": str(error)[:500]}
    if info.returncode != 0:
        return {"ready": False, "reason": "docker_engine_unavailable", "error": info.stderr[:500]}
    result: dict[str, object] = {"ready": True, "server_version": info.stdout.strip()}
    if image:
        try:
            image_check = subprocess.run(
                [client, "image", "inspect", image],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                env=_safe_environment(),
                shell=False,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {"ready": False, "reason": "docker_image_probe_timeout", "image": image}
        except OSError as error:
            return {"ready": False, "reason": "docker_image_probe_error", "error": str(error)[:500], "image": image}
        if image_check.returncode != 0:
            return {"ready": False, "reason": "sandbox_image_missing", "image": image}
    return result


def run_docker_sandbox(request: DockerSandboxRequest, *, cancel_event=None) -> SandboxResult:
    run_id = f"docker-{time.time_ns()}"
    if not request.approved:
        result = SandboxResult(
            run_id=run_id,
            status="rejected",
            stderr="Human approval is required for Docker Sandbox execution",
            command=request.command,
            workspace_path=request.workspace_path,
        )
        _append_audit(result)
        return result
    try:
        workspace = _resolve_workspace(request.workspace_path)
    except ValueError as error:
        result = SandboxResult(run_id=run_id, status="rejected", stderr=str(error), command=request.command, workspace_path=request.workspace_path)
        _append_audit(result)
        return result

    readiness = docker_readiness(request.image)
    if not readiness.get("ready"):
        detail = redact_sensitive_text(str(readiness.get("error", ""))).strip()
        result = SandboxResult(
            run_id=run_id,
            status="rejected",
            stderr=f"Docker Sandbox unavailable: {readiness.get('reason')}" + (f" ({detail[:300]})" if detail else ""),
            command=request.command,
            workspace_path=workspace_display_path(workspace),
        )
        _append_audit(result)
        return result

    client = shutil.which("docker") or "docker"
    command = build_docker_command(
        workspace,
        request.command,
        request.image,
        request.memory_mb,
        request.cpu_limit,
        run_id,
    )
    command[0] = client
    started = time.perf_counter()
    def cleanup_owned():
        try:
            subprocess.run([client, 'rm', '-f', run_id], stdin=subprocess.DEVNULL,
                capture_output=True, timeout=8, env=_safe_environment(), shell=False, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass  # Live verification/report must still detect an orphan if removal fails.
    try:
        completed = run_bounded(command, cwd=workspace, env=_safe_environment(),
            timeout=request.timeout_seconds, limit=request.max_output_chars,
            cancel_event=cancel_event, cleanup=cleanup_owned)
        status = 'failed' if completed.status == 'cancelled' else completed.status
        stdout, stderr, exit_code = completed.stdout, completed.stderr, completed.returncode
        if completed.status == 'cancelled': stderr += '\nExecution cancelled; owned container removal requested.'
        if completed.output_limited: stderr += '\nOutput limit exceeded; execution stopped.'
    except subprocess.TimeoutExpired as error:
        status, stdout, stderr, exit_code = "timed_out", error.stdout or "", error.stderr or "", None
        try:
            cleanup = subprocess.run(
                [client, "rm", "-f", run_id],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                env=_safe_environment(),
                shell=False,
                check=False,
            )
            if cleanup.returncode != 0:
                stderr = f"{stderr}\nDocker cleanup failed: {cleanup.stderr[:500]}".strip()
        except (OSError, subprocess.TimeoutExpired) as cleanup_error:
            stderr = f"{stderr}\nDocker cleanup failed: {cleanup_error}".strip()
    except OSError as error:
        status, stdout, stderr, exit_code = "failed", "", f"Docker Sandbox could not start: {error}", None

    result = SandboxResult(
        run_id=run_id,
        status=status,
        exit_code=exit_code,
        stdout=redact_sensitive_text(stdout)[:request.max_output_chars],
        stderr=redact_sensitive_text(stderr)[:request.max_output_chars],
        duration_ms=round((time.perf_counter() - started) * 1000),
        command=request.command,
        workspace_path=workspace_display_path(workspace),
        test_summary=summarize_test_output(f"{stdout}\n{stderr}"),
        failure_details=extract_failure_details(f"{stdout}\n{stderr}"),
    )
    _append_audit(result)
    return result


async def run_docker_sandbox_async(request: DockerSandboxRequest) -> SandboxResult:
    """Cancellation reaches the worker; never leave a to_thread container running."""
    cancelled = threading.Event()
    task = asyncio.create_task(asyncio.to_thread(run_docker_sandbox, request, cancel_event=cancelled))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        cancelled.set()
        while not task.done():
            try: await asyncio.shield(task)
            except asyncio.CancelledError: continue
        # Consume a worker exception without replacing the caller's cancellation.
        try: task.result()
        except Exception: pass
        raise
