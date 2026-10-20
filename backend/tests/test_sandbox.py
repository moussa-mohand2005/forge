import json
from pathlib import Path

import pytest

from app.sandbox import SandboxRequest, _resolve_workspace, extract_failure_details, run_sandbox, summarize_test_output


def test_summarizes_common_test_runner_counts():
    summary = summarize_test_output("2 passed, 1 failed, 3 skipped, 1 xfailed")

    assert summary == {"passed": 2, "failed": 1, "skipped": 3, "xfailed": 1}


def test_extracts_bounded_failure_details():
    output = "FAILED tests/test_math.py::test_add - AssertionError\n× adds two values\n"

    assert extract_failure_details(output) == [
        "tests/test_math.py::test_add - AssertionError",
        "adds two values",
    ]


def test_rejects_shell_syntax():
    with pytest.raises(ValueError, match="Shell syntax"):
        SandboxRequest(command=["pytest", "tests", ";", "whoami"])


def test_rejects_non_test_command():
    with pytest.raises(ValueError, match="Only pytest"):
        SandboxRequest(command=["python", "-c", "print('bad')"])


@pytest.mark.parametrize("command", [["npm", "run", "build"], ["npm", "run", "lint"], ["npm", "run", "typecheck"]])
def test_accepts_read_only_npm_quality_checks(command):
    assert SandboxRequest(command=command).command == command


def test_rejects_npm_test_selector_escape():
    with pytest.raises(ValueError, match="Only npm"):
        SandboxRequest(command=["npm", "test", "--", "--run", "../secret.test.ts"])


def test_rejects_workspace_escape():
    with pytest.raises(ValueError):
        _resolve_workspace("..")


@pytest.mark.anyio
async def test_runs_allowlisted_pytest_command(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.sandbox.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("app.sandbox.AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr("app.sandbox.AUDIT_FILE", tmp_path / "audit" / "sandbox.jsonl")
    request = SandboxRequest(workspace_path=".", command=["pytest", "--version"], timeout_seconds=10)

    result = await run_sandbox(request)

    assert result.status == "completed"
    assert result.exit_code == 0
    assert "pytest" in result.stdout.lower()
    assert (tmp_path / "audit" / "sandbox.jsonl").is_file()


@pytest.mark.anyio
async def test_stops_a_timed_out_test(tmp_path: Path, monkeypatch):
    (tmp_path / "test_sleep.py").write_text(
        "import time\n\ndef test_sleep():\n    time.sleep(3)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("app.sandbox.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("app.sandbox.AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr("app.sandbox.AUDIT_FILE", tmp_path / "audit" / "sandbox.jsonl")

    result = await run_sandbox(
        SandboxRequest(workspace_path=".", command=["pytest", "-q", "test_sleep.py"], timeout_seconds=1)
    )

    assert result.status == "timed_out"


@pytest.mark.anyio
async def test_bounds_test_output(tmp_path: Path, monkeypatch):
    (tmp_path / "test_output.py").write_text(
        "def test_output():\n    print('x' * 10000)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("app.sandbox.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("app.sandbox.AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr("app.sandbox.AUDIT_FILE", tmp_path / "audit" / "sandbox.jsonl")

    result = await run_sandbox(
        SandboxRequest(
            workspace_path=".",
            command=["pytest", "-q", "-s", "test_output.py"],
            max_output_chars=1_000,
        )
    )

    assert result.status == "completed"
    assert len(result.stdout) <= 1_000


@pytest.mark.anyio
async def test_redacts_secret_from_sandbox_output(tmp_path: Path, monkeypatch):
    (tmp_path / "test_secret.py").write_text(
        "def test_secret():\n    print('TOKEN=ghp_abcdefghijklmnopqrstuvwxyz')\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("app.sandbox.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("app.sandbox.AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr("app.sandbox.AUDIT_FILE", tmp_path / "audit" / "sandbox.jsonl")

    result = await run_sandbox(
        SandboxRequest(workspace_path=".", command=["pytest", "-q", "-s", "test_secret.py"])
    )

    assert result.status == "completed"
    assert "ghp_abcdefghijklmnopqrstuvwxyz" not in result.stdout
    assert "[REDACTED]" in result.stdout


@pytest.mark.anyio
async def test_runs_allowlisted_npm_test_without_a_shell(tmp_path: Path, monkeypatch):
    (tmp_path / "package.json").write_text(
        json.dumps({"scripts": {"test": "node -e \"console.log('sandbox npm ok')\""}}),
        encoding="utf-8",
    )
    monkeypatch.setattr("app.sandbox.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("app.sandbox.AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr("app.sandbox.AUDIT_FILE", tmp_path / "audit" / "sandbox.jsonl")

    result = await run_sandbox(
        SandboxRequest(workspace_path=".", command=["npm", "test"], timeout_seconds=20)
    )

    assert result.status == "completed"
    assert "sandbox npm ok" in result.stdout


@pytest.mark.anyio
async def test_missing_runner_returns_structured_failure(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.sandbox.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("app.sandbox.AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr("app.sandbox.AUDIT_FILE", tmp_path / "audit" / "sandbox.jsonl")
    monkeypatch.setattr("app.sandbox._prepare_command", lambda command: ["missing-runner.exe"])

    result = await run_sandbox(
        SandboxRequest(workspace_path=".", command=["pytest", "--version"])
    )

    assert result.status == "failed"
    assert result.exit_code is None
    assert "could not start" in result.stderr.lower()
