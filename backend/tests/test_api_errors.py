from fastapi.testclient import TestClient

from app.main import app


def test_validation_error_has_stable_safe_contract():
    response = TestClient(app).post("/api/project/manifest", json={"workspace_path": ".."})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "input_invalid"
    assert body["detail"] == "Invalid request payload."
    assert body["request_id"] == response.headers["X-Forge-Request-ID"]


def test_approval_error_has_stable_safe_contract():
    response = TestClient(app).post("/api/sandbox/run", json={"command": ["pytest"], "approved": False})
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "approval_required"
    assert body["request_id"] == response.headers["X-Forge-Request-ID"]


def test_unexpected_error_does_not_leak_secret(monkeypatch):
    def fail(_request):
        raise RuntimeError("token=secret-value source=private")

    monkeypatch.setattr("app.main.build_manifest", fail)
    response = TestClient(app, raise_server_exceptions=False).post("/api/project/manifest", json={"workspace_path": "sample-frontend-app"})
    assert response.status_code == 500
    body = response.json()
    assert body["code"] == "internal_error"
    assert body["detail"] == "Forge could not complete the request."
    assert body["request_id"] == response.headers["X-Forge-Request-ID"]
    assert "secret-value" not in response.text
