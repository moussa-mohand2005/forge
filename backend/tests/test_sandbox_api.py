from fastapi.testclient import TestClient

from app.main import app


def test_sandbox_policy_is_explicit():
    response = TestClient(app).get("/api/sandbox/policy")

    assert response.status_code == 200
    assert response.json()["shell"] is False
    assert "pytest" in response.json()["allowed_executables"]


def test_sandbox_rejects_arbitrary_command():
    response = TestClient(app).post(
        "/api/sandbox/run",
        json={"command": ["powershell", "-Command", "Get-ChildItem"]},
    )

    assert response.status_code == 422


def test_sandbox_route_requires_human_approval():
    response = TestClient(app).post(
        "/api/sandbox/run",
        json={"command": ["pytest", "--version"]},
    )

    assert response.status_code == 409
    assert "approval" in response.json()["detail"].lower()


def test_unapproved_sandbox_route_is_audited(monkeypatch, tmp_path):
    import json
    import app.sandbox as sandbox

    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr(sandbox, "AUDIT_FILE", tmp_path / "audit" / "sandbox.jsonl")

    response = TestClient(app).post(
        "/api/sandbox/run",
        json={"workspace_path": ".", "command": ["pytest", "--version"]},
    )

    assert response.status_code == 409
    event = json.loads(sandbox.AUDIT_FILE.read_text(encoding="utf-8").splitlines()[-1])
    assert event["status"] == "rejected"
    assert event["command"] == ["pytest", "--version"]


def test_sandbox_route_accepts_explicit_human_approval(monkeypatch, tmp_path):
    import app.sandbox as sandbox

    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr(sandbox, "AUDIT_FILE", tmp_path / "audit" / "sandbox.jsonl")

    response = TestClient(app).post(
        "/api/sandbox/run",
        json={"workspace_path": ".", "command": ["pytest", "--version"], "approved": True},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "completed"
