from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
import app.sandbox as sandbox


def test_deploy_plan_detects_node_and_docker_targets(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "package.json").write_text(
        '{"scripts":{"build":"vite build","start":"node server.js"}}', encoding="utf-8"
    )
    (workspace / "Dockerfile").write_text("FROM node:20\n", encoding="utf-8")

    response = TestClient(app).post("/api/deploy/plan", json={"workspace_path": "project"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["mutating"] is False
    assert payload["approval_required"] is True
    assert "node" in payload["targets"]
    assert "docker" in payload["targets"]
    assert ["npm", "run", "build"] in payload["checks"]
    assert ["docker", "build", "."] in payload["proposed_commands"]


def test_deploy_plan_warns_when_no_deploy_artifacts_exist(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    (tmp_path / "project").mkdir()

    response = TestClient(app).post("/api/deploy/plan", json={"workspace_path": "project"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["targets"] == []
    assert any("No deployment" in warning for warning in payload["warnings"])


def test_deploy_plan_is_read_only_tool(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    (tmp_path / "project").mkdir()

    response = TestClient(app).post("/api/tools/call", json={
        "name": "deploy.plan", "payload": {"workspace_path": "project"}
    })

    assert response.status_code == 200
    assert response.json()["permission"] == "read"
