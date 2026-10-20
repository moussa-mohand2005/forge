import json
import logging

from fastapi.testclient import TestClient

from app.main import app


def test_api_request_emits_structured_safe_log(caplog):
    caplog.set_level(logging.INFO, logger="forge.request")

    response = TestClient(app).get("/api/health")

    assert response.status_code == 200
    request_id = response.headers["X-Forge-Request-ID"]
    events = [json.loads(record.message) for record in caplog.records if record.name == "forge.request"]
    event = next(item for item in events if item["path"] == "/api/health")
    assert event["status_code"] == 200
    assert event["request_id"] == request_id
    assert "body" not in event
    assert "headers" not in event
