"""Exercise production routes/client parsing; replace only remote inference HTTP."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import llm_client
from app.main import app
from app.model_output import failure_analysis_output


def serve_output(monkeypatch, content, finish_reason="stop", usage=None):
    def respond(request):
        if request.url.path == '/props':
            return httpx.Response(200, json={'default_generation_settings': {'n_ctx': 2048}})
        if request.url.path == '/apply-template':
            return httpx.Response(200, json={'prompt': 'formatted fixture prompt'})
        if request.url.path == '/tokenize':
            return httpx.Response(200, json={'tokens': [1, 2, 3]})
        return httpx.Response(200, json={
        "choices": [{"message": {"role": "assistant", "content": content},
                     "finish_reason": finish_reason}],
        "model": "fixture-model",
        "usage": usage if usage is not None else {"prompt_tokens": 30, "completion_tokens": 20},
        })
    transport = httpx.MockTransport(respond)
    client_type = httpx.AsyncClient
    monkeypatch.setattr(llm_client.httpx, "AsyncClient",
                        lambda **kwargs: client_type(transport=transport, **kwargs))


def post(endpoint):
    body = {"file_path": "src/add.ts", "file_content": "export const add = (a, b) => a + b;"}
    if endpoint == "chat":
        body["message"] = "Explain this file"
    return TestClient(app).post(f"/api/{endpoint}", json=body)


@pytest.mark.parametrize("endpoint,content", [
    ("chat", "This function adds"),
    ("analyze", '{"summary":"OK","findings":[]}'),
    ("tests/generate", '{"test_code":"it(\'works\', () => {});","explanation":"Addition"}'),
])
@pytest.mark.parametrize("reason", ["length", "content_filter", None])
def test_incomplete_completion_is_not_returned_as_success(monkeypatch, endpoint, content, reason):
    serve_output(monkeypatch, content, reason)
    response = post(endpoint)
    assert response.status_code == 503
    assert "detail" in response.json()


@pytest.mark.parametrize("content", [
    '{"test_code": "import { add }',
    'describe("addition", () => {});',
    '{"test_code": 123, "explanation":"test"}',
    '{"test_code": "it(\'ok\', () => {});"}',
    '{"test_code": "   ", "explanation":"test"}',
    '{"test_code": "{\\n \\"test_code\\":", "explanation":"test"}',
])
def test_invalid_test_payload_is_rejected(monkeypatch, content):
    serve_output(monkeypatch, content)
    assert post("tests/generate").status_code == 503


@pytest.mark.parametrize("payload", [
    {}, {"findings": []}, {"summary": "OK"},
    {"summary": " ", "findings": []},
    {"summary": "Issue", "findings": [{"title": "Bug", "severity": "urgent",
        "line": 1, "explanation": "Wrong", "suggestion": "Fix"}]},
    {"summary": "Issue", "findings": [{"title": "Bug", "severity": "high",
        "line": 99, "explanation": "Wrong", "suggestion": "Fix"}]},
])
def test_invalid_analysis_is_a_controlled_error(monkeypatch, payload):
    serve_output(monkeypatch, json.dumps(payload))
    assert post("analyze").status_code == 503


@pytest.mark.parametrize("fenced", [False, True])
def test_complete_structured_tests_are_preserved(monkeypatch, fenced):
    code = "import { it, expect } from 'vitest';\nit('adds', () => expect(1 + 2).toBe(3));"
    content = json.dumps({"test_code": code, "explanation": "Checks addition."})
    serve_output(monkeypatch, f"```json\n{content}\n```" if fenced else content)
    response = post("tests/generate")
    assert response.status_code == 200
    assert response.json()["test_code"] == code
    assert response.json()["model"] == "fixture-model"


def test_complete_chat_is_preserved(monkeypatch):
    serve_output(monkeypatch, "Adds two values.")
    response = post("chat")
    assert response.status_code == 200
    assert response.json()["answer"] == "Adds two values."


@pytest.mark.parametrize("usage", [{"prompt_tokens": "broken"}, {"completion_tokens": -1}])
def test_invalid_usage_does_not_escape_as_server_crash(monkeypatch, usage):
    serve_output(monkeypatch, "Adds two values.", usage=usage)
    assert post("chat").status_code == 503


def test_failure_analysis_output_requires_structured_fields():
    result = failure_analysis_output(
        '{"summary":"Assertion mismatch.","likely_causes":["Expected value is stale."],"next_steps":["Inspect the fixture."],"confidence":"high"}'
    )

    assert result["confidence"] == "high"
    assert result["likely_causes"] == ["Expected value is stale."]


def test_failure_analysis_route_returns_structured_result(monkeypatch):
    serve_output(monkeypatch, '{"summary":"Assertion mismatch.","likely_causes":["Expected value is stale."],"next_steps":["Inspect the fixture."],"confidence":"high"}')
    response = TestClient(app).post("/api/tests/analyze-failure", json={
        "failure_details": ["tests/add.test.ts > adds"],
        "stdout": "1 failed",
        "stderr": "",
        "command": ["npm", "test"],
        "file_path": "src/add.ts",
        "file_content": "export const add = (a, b) => a + b;",
    })

    assert response.status_code == 200
    assert response.json()["confidence"] == "high"
