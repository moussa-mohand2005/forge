import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
import app.git_ci as git_ci
import app.sandbox as sandbox


def set_test_root(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(git_ci, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "AUDIT_DIR", tmp_path / "backend" / "runtime" / "audit")
    monkeypatch.setattr(sandbox, "AUDIT_FILE", tmp_path / "backend" / "runtime" / "audit" / "sandbox.jsonl")


def test_local_project_workflow_and_sandbox_execution(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    project = tmp_path / "local-project"
    (project / "tests").mkdir(parents=True)
    (project / "package.json").write_text(
        json.dumps({"scripts": {"test": "vitest run", "build": "vite build"}}),
        encoding="utf-8",
    )
    (project / "requirements.txt").write_text("pytest\n", encoding="utf-8")
    (project / "tests" / "test_smoke.py").write_text(
        "def test_smoke():\n    assert 2 + 2 == 4\n",
        encoding="utf-8",
    )

    client = TestClient(app)
    plan = client.post("/api/ci/plan", json={"workspace_path": "local-project"})
    assert plan.status_code == 200
    assert plan.json()["checks"] == [["npm", "test"], ["npm", "run", "build"], ["pytest", "-q"]]

    workflow = client.post("/api/workflows/inspect", json={"workspace_path": "local-project"})
    assert workflow.status_code == 200
    assert workflow.json()["status"] == "completed"
    assert workflow.json()["nodes"] == ["git_status", "ci_plan", "quality_scan", "security_audit", "project_manifest"]
    assert workflow.json()["artifacts"]["git_review"]["available"] is False

    execution = client.post(
        "/api/sandbox/run",
        json={"workspace_path": "local-project", "command": ["pytest", "-q"], "approved": True},
    )
    assert execution.status_code == 200
    assert execution.json()["status"] == "completed"
    assert execution.json()["exit_code"] == 0
    assert "1 passed" in execution.json()["stdout"]
    assert execution.json()["test_summary"] == {"passed": 1}


def test_bug_fix_approval_and_retest_flow(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    project = tmp_path / "bug-project"
    (project / "tests").mkdir(parents=True)
    # A root conftest.py makes the project root importable when the sandbox runs
    # the `pytest` console script (which, unlike `python -m pytest`, does not put
    # the working directory on sys.path), so `from app import answer` resolves
    # the same way on every OS instead of failing collection in a clean CI.
    (project / "conftest.py").write_text("", encoding="utf-8")
    (project / "app.py").write_text("def answer():\n    return 1\n", encoding="utf-8")
    (project / "tests" / "test_app.py").write_text(
        "from app import answer\n\ndef test_answer():\n    assert answer() == 2\n",
        encoding="utf-8",
    )
    client = TestClient(app)
    edit = {"workspace_path": "bug-project", "file_path": "app.py", "expected_text": "return 1", "replacement_text": "return 2"}
    before = client.post("/api/sandbox/run", json={"workspace_path": "bug-project", "command": ["pytest", "-q"], "approved": True}).json()
    assert before["status"] == "failed", before
    assert client.post("/api/files/edit", json={**edit, "approved": False}).status_code == 409
    applied = client.post("/api/files/edit", json={**edit, "approved": True})
    assert applied.status_code == 200
    assert applied.json()["status"] == "applied"
    assert applied.json()["backup_id"]
    after = client.post("/api/sandbox/run", json={"workspace_path": "bug-project", "command": ["pytest", "-q"], "approved": True}).json()
    assert after["status"] == "completed", after
    assert after["test_summary"] == {"passed": 1}, after


def test_git_project_inspection_is_read_only(tmp_path: Path, monkeypatch):
    if shutil.which("git") is None:
        pytest.skip("git executable is required for the Git-project integration check")
    set_test_root(tmp_path, monkeypatch)
    project = tmp_path / "git-project"
    project.mkdir()
    (project / "README.md").write_text("# Git project\n", encoding="utf-8")
    commands = [
        ["git", "init"],
        ["git", "config", "user.email", "forge-tests@example.invalid"],
        ["git", "config", "user.name", "Forge Tests"],
        ["git", "add", "README.md"],
        ["git", "commit", "-m", "initial"],
    ]
    for command in commands:
        completed = subprocess.run(command, cwd=project, capture_output=True, text=True, check=False)
        assert completed.returncode == 0, completed.stderr

    client = TestClient(app)
    status = client.post("/api/git/inspect", json={"workspace_path": "git-project", "operation": "status"})
    log = client.post("/api/git/inspect", json={"workspace_path": "git-project", "operation": "log"})
    workflow = client.post("/api/workflows/inspect", json={"workspace_path": "git-project"})
    assert status.status_code == 200
    assert status.json()["mutating"] is False
    assert status.json()["status"] == "completed"
    assert log.status_code == 200
    assert log.json()["status"] == "completed"
    assert "initial" in log.json()["output"]
    assert workflow.status_code == 200
    assert workflow.json()["artifacts"]["git_review"]["available"] is True
    assert "##" in workflow.json()["artifacts"]["git_review"]["status"]
    assert workflow.json()["artifacts"]["git_review"]["diff"] == ""
    after_status = subprocess.run(["git", "status", "--porcelain"], cwd=project, capture_output=True, text=True, check=False)
    assert after_status.stdout.strip() == ""
