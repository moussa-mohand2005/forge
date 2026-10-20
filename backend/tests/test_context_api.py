from fastapi.testclient import TestClient

from app.main import app


def test_context_select_route_returns_provenance():
    response = TestClient(app).post("/api/context/select", json={
        "selected_file": "src/app.ts",
        "selected_content": "import './dep';",
        "mode": "compact",
        "candidates": [{"path": "src/dep.ts", "content": "export const x = 1;", "kind": "source"}],
    })
    assert response.status_code == 200
    assert response.json()["items"][0]["reason"] == "local_import"


def test_context_api_accepts_alias_provenance_and_rejects_sensitive_paths():
    client = TestClient(app)
    response = client.post('/api/context/select', json={
        'selected_file': 'src/main.ts', 'selected_content': "import '@/helper'",
        'candidates': [{'path': 'src/helper.ts', 'content': 'value', 'imported_by': ['src/main.ts']}],
    })
    assert response.status_code == 200
    assert response.json()['items'][0]['reason'] == 'local_import'
    response = client.post('/api/context/select', json={
        'selected_file': 'src/main.ts',
        'candidates': [{'path': '.env', 'content': 'SENSITIVE_SENTINEL'}],
    })
    assert response.status_code == 422
    assert 'SENSITIVE_SENTINEL' not in response.text


def test_context_tool_is_read_only():
    response = TestClient(app).get("/api/tools")
    item = next(item for item in response.json() if item["name"] == "context.select")
    assert item == {"name": "context.select", "description": "Select bounded related project context with provenance.", "permission": "read", "requires_approval": False}


def test_audit_summary_route_returns_bounded_aggregate():
    response = TestClient(app).get("/api/audit/summary")
    assert response.status_code == 200
    assert set(response.json()) >= {"events", "by_operation", "by_status"}


def test_audit_summary_tool_is_read_only():
    response = TestClient(app).get("/api/tools")
    item = next(item for item in response.json() if item["name"] == "audit.summary")
    assert item["permission"] == "read"
    assert item["requires_approval"] is False
