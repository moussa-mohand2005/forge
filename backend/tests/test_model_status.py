from fastapi.testclient import TestClient

from app.main import app
import app.model_status as model_status


def test_model_status_reports_connected_provider(monkeypatch):
    monkeypatch.setattr(model_status, "probe_model_server", lambda: {
        "status": "connected",
        "models": ["Qwen2.5-Coder-7B-Instruct"],
        "error": None,
    })

    response = TestClient(app).get("/api/model/status")

    assert response.status_code == 200
    assert response.json()["status"] == "connected"
    assert response.json()["models"] == ["Qwen2.5-Coder-7B-Instruct"]
    assert response.json()["local_only"] is True


def test_model_status_fails_closed_when_server_is_unavailable(monkeypatch):
    monkeypatch.setattr(model_status, "probe_model_server", lambda: {
        "status": "unavailable",
        "models": [],
        "error": "connection refused",
    })

    response = TestClient(app).get("/api/model/status")

    assert response.status_code == 200
    assert response.json()["status"] == "unavailable"
    assert response.json()["models"] == []
