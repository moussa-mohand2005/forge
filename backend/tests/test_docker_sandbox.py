from pathlib import Path
from types import SimpleNamespace

import app.docker_sandbox as docker_sandbox
import app.sandbox as sandbox
from fastapi.testclient import TestClient
from app.main import app


def test_docker_command_has_strong_isolation_flags(tmp_path: Path):
    command = docker_sandbox.build_docker_command(
        workspace=tmp_path,
        command=["pytest", "-q"],
        image="forge-sandbox-python:latest",
        memory_mb=1024,
        cpu_limit=1.0,
        container_name="forge-test-container",
    )

    assert command[:3] == ["docker", "run", "--rm"]
    assert command[3:5] == ["--name", "forge-test-container"]
    assert "--network=none" in command
    assert "--cap-drop=ALL" in command
    assert "--security-opt=no-new-privileges" in command
    assert "--read-only" in command
    assert "--pids-limit=128" in command
    assert "--memory=1024m" in command
    assert "--cpus=1.0" in command
    assert '--user=65534:65534' in command
    assert '--memory-swap=1024m' in command
    assert '--pull=never' in command
    assert any(str(tmp_path) in item and "dst=/workspace,readonly" in item for item in command)


def test_docker_request_selects_image_for_runner():
    assert docker_sandbox.DockerSandboxRequest(command=["pytest", "-q"]).image == "forge-sandbox-python:latest"
    assert docker_sandbox.DockerSandboxRequest(command=["npm", "test"]).image == "forge-sandbox-node:latest"


def test_docker_readiness_fails_closed_when_client_is_missing(monkeypatch):
    monkeypatch.setattr(docker_sandbox.shutil, "which", lambda _: None)

    readiness = docker_sandbox.docker_readiness()

    assert readiness["ready"] is False
    assert readiness["reason"] == "docker_client_missing"


def test_docker_readiness_fails_closed_when_engine_is_unavailable(monkeypatch):
    monkeypatch.setattr(docker_sandbox.shutil, "which", lambda _: "docker")
    monkeypatch.setattr(
        docker_sandbox.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout="", stderr="engine down"),
    )

    readiness = docker_sandbox.docker_readiness()

    assert readiness["ready"] is False
    assert readiness["reason"] == "docker_engine_unavailable"


def test_docker_readiness_handles_probe_timeout(monkeypatch):
    monkeypatch.setattr(docker_sandbox.shutil, "which", lambda _: "docker")

    def timeout(*args, **kwargs):
        raise docker_sandbox.subprocess.TimeoutExpired(args[0], 8)

    monkeypatch.setattr(docker_sandbox.subprocess, "run", timeout)

    readiness = docker_sandbox.docker_readiness()

    assert readiness["ready"] is False
    assert readiness["reason"] == "docker_probe_timeout"


def test_docker_readiness_checks_the_configured_image(monkeypatch):
    monkeypatch.setattr(docker_sandbox.shutil, "which", lambda _: "docker")
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout="27.5", stderr="")

    monkeypatch.setattr(docker_sandbox.subprocess, "run", fake_run)

    readiness = docker_sandbox.docker_readiness("forge-sandbox-python:latest")

    assert readiness["ready"] is True
    assert len(calls) == 2


def test_docker_run_rejects_when_image_is_missing(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(docker_sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr(sandbox, "AUDIT_FILE", tmp_path / "audit" / "sandbox.jsonl")
    monkeypatch.setattr(docker_sandbox, "docker_readiness", lambda image: {"ready": False, "reason": "sandbox_image_missing"})

    result = docker_sandbox.run_docker_sandbox(
        docker_sandbox.DockerSandboxRequest(command=["pytest", "-q"], approved=True)
    )

    assert result.status == "rejected"
    assert "sandbox_image_missing" in result.stderr


def test_docker_run_requires_approval_before_readiness_probe(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(docker_sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr(sandbox, "AUDIT_FILE", tmp_path / "audit" / "sandbox.jsonl")

    def should_not_probe(_image):
        raise AssertionError("Docker readiness must not be probed without approval")

    monkeypatch.setattr(docker_sandbox, "docker_readiness", should_not_probe)
    result = docker_sandbox.run_docker_sandbox(
        docker_sandbox.DockerSandboxRequest(command=["pytest", "-q"], approved=False)
    )

    assert result.status == "rejected"
    assert "approval" in result.stderr.lower()


def test_docker_run_redacts_sensitive_output(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(docker_sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr(sandbox, "AUDIT_FILE", tmp_path / "audit" / "sandbox.jsonl")
    monkeypatch.setattr(docker_sandbox, "docker_readiness", lambda image: {"ready": True})
    monkeypatch.setattr(docker_sandbox.shutil, "which", lambda _: "docker")
    monkeypatch.setattr(
        docker_sandbox,
        "run_bounded",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout="token=super-secret-value",
            stderr="Bearer abcdefghijklmnop",
            status='completed', output_limited=False,
        ),
    )

    result = docker_sandbox.run_docker_sandbox(
        docker_sandbox.DockerSandboxRequest(command=["pytest", "-q"], approved=True)
    )

    assert result.status == "completed"
    assert "super-secret-value" not in result.stdout
    assert "[REDACTED]" in result.stdout
    assert "abcdefghijklmnop" not in result.stderr


def test_docker_run_uses_the_isolation_command(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(docker_sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr(sandbox, "AUDIT_FILE", tmp_path / "audit" / "sandbox.jsonl")
    monkeypatch.setattr(docker_sandbox, "docker_readiness", lambda image: {"ready": True})
    monkeypatch.setattr(docker_sandbox.shutil, "which", lambda _: "docker")
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        return SimpleNamespace(returncode=0, stdout="1 passed", stderr="", status='completed', output_limited=False)

    monkeypatch.setattr(docker_sandbox, "run_bounded", fake_run)
    result = docker_sandbox.run_docker_sandbox(
        docker_sandbox.DockerSandboxRequest(command=["pytest", "-q"], approved=True)
    )

    assert result.status == "completed"
    assert result.test_summary == {"passed": 1}
    assert "--network=none" in captured["command"]


def test_docker_timeout_force_removes_the_named_container(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(docker_sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr(sandbox, "AUDIT_FILE", tmp_path / "audit" / "sandbox.jsonl")
    monkeypatch.setattr(docker_sandbox, "docker_readiness", lambda image: {"ready": True})
    monkeypatch.setattr(docker_sandbox.shutil, "which", lambda _: "docker")
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if command[1:3] == ["rm", "-f"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise docker_sandbox.subprocess.TimeoutExpired(command, 1, output="partial output", stderr="")

    monkeypatch.setattr(docker_sandbox.subprocess, "run", fake_run)
    monkeypatch.setattr(docker_sandbox, 'run_bounded', fake_run)

    result = docker_sandbox.run_docker_sandbox(
        docker_sandbox.DockerSandboxRequest(command=["pytest", "-q"], approved=True, timeout_seconds=1)
    )

    assert result.status == "timed_out"
    assert len(calls) == 2
    name_index = calls[0].index("--name") + 1
    assert calls[1] == ["docker", "rm", "-f", calls[0][name_index]]


def test_docker_endpoint_requires_human_approval():
    response = TestClient(app).post(
        "/api/sandbox/docker/run",
        json={"workspace_path": ".", "command": ["pytest", "--version"], "approved": False},
    )

    assert response.status_code == 409


def test_image_cannot_be_a_docker_option(monkeypatch):
    import pytest
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        docker_sandbox.DockerSandboxRequest(command=['pytest'], image='--privileged')
    monkeypatch.setenv('FORGE_DOCKER_SANDBOX_IMAGE', '--privileged')
    with pytest.raises(ValidationError):
        docker_sandbox.DockerSandboxRequest(command=['pytest'])


def test_repeated_cancellation_waits_for_worker_cleanup(monkeypatch):
    import asyncio, threading
    started=threading.Event(); release=threading.Event(); finished=threading.Event()
    def worker(request, **kwargs):
        started.set(); release.wait(5); finished.set()
        return None
    monkeypatch.setattr(docker_sandbox,'run_docker_sandbox',worker)
    async def run():
        task=asyncio.create_task(docker_sandbox.run_docker_sandbox_async(docker_sandbox.DockerSandboxRequest(command=['pytest'],approved=True)))
        while not started.is_set(): await asyncio.sleep(0.01)
        task.cancel(); await asyncio.sleep(0.02); task.cancel(); await asyncio.sleep(0.02)
        assert not task.done(), 'Cancellation may propagate only after worker cleanup finishes'
        release.set()
        try: await task
        except asyncio.CancelledError: pass
        assert finished.is_set()
    try: asyncio.run(run())
    finally: release.set()
