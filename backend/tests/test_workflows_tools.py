from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
import app.git_ci as git_ci
import app.sandbox as sandbox


def set_test_root(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(git_ci, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)


def test_tool_catalog_exposes_permissions():
    response = TestClient(app).get("/api/tools")

    assert response.status_code == 200
    tools = {item["name"]: item for item in response.json()}
    assert tools["git.inspect"]["requires_approval"] is False
    assert tools["sandbox.run"]["requires_approval"] is True
    assert tools["file.edit"]["requires_approval"] is True


def test_sandbox_tool_requires_human_approval():
    response = TestClient(app).post(
        "/api/tools/call",
        json={"name": "sandbox.run", "payload": {"command": ["pytest", "--version"]}, "approved": False},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Human approval is required for this tool"


def test_file_edit_tool_requires_human_approval():
    response = TestClient(app).post(
        "/api/tools/call",
        json={"name": "file.edit", "payload": {"file_path": "sample.py", "expected_text": "old", "replacement_text": "new"}, "approved": False},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Human approval is required for this tool"


def test_denied_tool_call_is_audited(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    response = TestClient(app).post(
        "/api/tools/call",
        json={"name": "sandbox.run", "payload": {"command": ["pytest", "--version"]}, "approved": False},
    )

    assert response.status_code == 409
    audit_file = tmp_path / "backend" / "runtime" / "audit" / "tools.jsonl"
    assert audit_file.is_file()
    assert "approval_required" in audit_file.read_text(encoding="utf-8")


def test_inspection_workflow_runs_read_only_nodes(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    (tmp_path / "unsafe.py").write_text("value = eval(user_input)\n", encoding="utf-8")
    response = TestClient(app).post(
        "/api/workflows/inspect",
        json={"workspace_path": "."},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["nodes"] == ["git_status", "ci_plan", "quality_scan", "security_audit", "project_manifest"]
    assert body["artifacts"]["quality_scan"]["summary"]["high"] == 1
    assert body["artifacts"]["security_audit"]["summary"]["quality_high"] == 1
    assert body["artifacts"]["project_manifest"]["files_scanned"] == 1
    assert body["approval_required"] is False
