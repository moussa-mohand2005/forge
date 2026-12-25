import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.model_adapters import DEFAULT_ADAPTER_AGENTS
from app.rag_service import Scope


@pytest.mark.parametrize(
    "agent,expected",
    [
        ("documentation", "README.md"),
        ("devops", "deploy.py"),
        ("test-generation", "test_app.py"),
        ("debugging", "test_app.py"),
        ("code-analysis", "logic.py"),
        ("code-review", "logic.py"),
    ],
)
def test_langgraph_retrieval_and_adapter(monkeypatch, agent, expected):
    project = uuid4()
    monkeypatch.setenv("FORGE_LORA_PATH", "adapter.gguf")
    monkeypatch.delenv("FORGE_ADAPTER_AGENTS", raising=False)

    def lookup(key, scope, question):
        assert key == project and scope.allowed() is None
        return {
            "engines": {},
            "results": [
                dict(
                    path=p,
                    start_line=1,
                    end_line=1,
                    content="sample",
                    digest="a" * 64,
                    chunks=[dict(ranks={"bm25": 1})],
                )
                for p in ["test_app.py", "logic.py", "README.md", "deploy.py"]
            ],
        }

    async def budget(client, url, payload):
        assert "Repository excerpts" in payload["messages"][-1]["content"]
        return {"capacity": 4096}

    async def completion(client, url, payload, model):
        assert payload["lora"][0]["scale"] == float(agent in DEFAULT_ADAPTER_AGENTS)
        assert expected in payload["messages"][-1]["content"]
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr("app.rag_service.lookup", lookup)
    monkeypatch.setattr("app.token_budget.check_budget", budget)
    monkeypatch.setattr("app.agent_service.generate_completion", completion)
    response = TestClient(app).post(
        "/api/workflows/agent",
        json={
            "agent_id": agent,
            "task": "Inspect logic",
            "rag": {"project_id": str(project), "scope": "project"},
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["steps"] == ["select_agent", "retrieve_context", "run_agent"]
    assert response.json()["retrieval"]["sources"][0]["path"] == expected


def test_empty_selection_cannot_widen_to_project():
    for scope in ("files", "current"):
        with pytest.raises(ValueError):
            Scope(scope=scope)


@pytest.mark.skipif(os.getenv("FORGE_TEST_INDEX") != "1", reason="requires local PostgreSQL and BGE")
def test_knowledge_endpoints(tmp_path):
    from app.database import database

    project = uuid4()
    path = tmp_path / "app.py"
    path.write_text("def render(): pass")
    (tmp_path / "second.py").write_text("def render(): return 42")
    with database() as db:
        db.execute(
            "INSERT INTO forge.projects(id,name,path) VALUES (%s,'fixture',%s)", (project, str(tmp_path))
        )
    url = f"/api/workspace/projects/{project}/knowledge"
    client = TestClient(app)
    try:
        for suffix in ("/index", "/index?rebuild=true"):
            assert client.post(url + suffix).status_code == 202
            info = client.get(url).json()
            assert info["stage"] == "idle" and info["files"] == info["vectors"] == 2, info
        for scope in (dict(scope="current", opened="app.py"), dict(scope="files", paths=["app.py"])):
            data = client.post(url + "/search", json=dict(question="render", **scope)).json()
            assert [r["path"] for r in data["results"]] == ["app.py"]
        source = data["results"][0]
        assert client.post(url + "/reference", json=source).json()["valid"]
        path.write_text("def renamed(): pass")
        assert not client.post(url + "/reference", json=source).json()["valid"]
        assert client.post(url + "/clear").json()["cleared"]
        assert not client.get(url).json()["chunks"]
        assert path.read_text() == "def renamed(): pass"
    finally:
        with database() as db:
            db.execute("DELETE FROM forge.projects WHERE id=%s", (project,))
