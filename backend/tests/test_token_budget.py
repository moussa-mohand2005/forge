import json
import httpx
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app import llm_client


@pytest.mark.parametrize('count,expected', [(100, 200), (2000, 503)])
def test_budget_uses_server_tokens_and_reserves_completion(monkeypatch, count, expected):
    calls = []
    def handle(request):
        calls.append(request.url.path)
        if request.url.path == '/props':
            return httpx.Response(200, json={'default_generation_settings': {'n_ctx': 2048}})
        if request.url.path == '/apply-template':
            payload = json.loads(request.content)
            assert payload['messages'][-1]['content'].startswith('Explain')
            return httpx.Response(200, json={'prompt': 'formatted prompt'})
        if request.url.path == '/tokenize':
            payload = json.loads(request.content)
            assert payload['content'] == 'formatted prompt'
            assert payload['parse_special'] is True
            return httpx.Response(200, json={'tokens': [1] * count})
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': 'Explanation'}}], 'usage': {}})
    client_type = httpx.AsyncClient
    transport = httpx.MockTransport(handle)
    monkeypatch.setattr(llm_client.httpx, 'AsyncClient', lambda **kwargs: client_type(transport=transport, **kwargs))
    response = TestClient(app).post('/api/chat', json={'message': 'Explain'})
    assert response.status_code == expected
    assert '/tokenize' in calls
    assert ('/v1/chat/completions' in calls) == (expected == 200)


def test_missing_tokenizer_fails_closed(monkeypatch):
    client_type = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(404))
    monkeypatch.setattr(llm_client.httpx, 'AsyncClient', lambda **kwargs: client_type(transport=transport, **kwargs))
    response = TestClient(app).post('/api/chat', json={'message': 'Explain'})
    assert response.status_code == 503
