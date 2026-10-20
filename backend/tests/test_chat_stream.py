import asyncio
import json
from uuid import UUID, uuid5

import httpx
import pytest
from fastapi.testclient import TestClient

from app import llm_client, workspace_api
from app.main import app
from app.schemas import ChatRequest


class ModelStream(httpx.AsyncByteStream):
    def __init__(self, finish='stop', fail=False):
        self.finish = finish
        self.fail = fail
        self.closed = False
        self.waiting = asyncio.Event()
        self.release = asyncio.Event()

    async def __aiter__(self):
        yield b'data: {"choices":[{"delta":{"content":"Hello "},"finish_reason":null}]}\n\n'
        self.waiting.set()
        await self.release.wait()
        if self.fail:
            raise httpx.ReadError('Connection lost')
        yield ('data: ' + json.dumps({'choices': [{'delta': {'content': 'مرحبا'}, 'finish_reason': None}]}) + '\n\n').encode()
        yield ('data: ' + json.dumps({'model': 'test-model', 'choices': [{'delta': {}, 'finish_reason': self.finish}]}) + '\n\n').encode()
        yield b'data: {"choices":[],"usage":{"prompt_tokens":3,"completion_tokens":2}}\n\ndata: [DONE]\n\n'

    async def aclose(self):
        self.closed = True


def install_model(monkeypatch, stream):
    original = httpx.AsyncClient

    def handler(request):
        if request.url.path == '/props':
            return httpx.Response(200, json={'default_generation_settings': {'n_ctx': 4096}})
        if request.url.path == '/apply-template':
            return httpx.Response(200, json={'prompt': 'Hello'})
        if request.url.path == '/tokenize':
            return httpx.Response(200, json={'tokens': [1, 2, 3]})
        payload = json.loads(request.content)
        assert payload['stream'] is True
        assert payload['stream_options']['include_usage'] is True
        return httpx.Response(200, stream=stream)

    monkeypatch.setattr(llm_client.httpx, 'AsyncClient', lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setattr(llm_client, 'record_inference', lambda *args: None)


def test_first_delta_arrives_before_model_finishes(monkeypatch):
    async def run():
        stream = ModelStream()
        install_model(monkeypatch, stream)
        events = llm_client.stream_chat(ChatRequest(message='Hello'))
        assert await anext(events) == {'type': 'delta', 'content': 'Hello '}
        assert not stream.release.is_set()
        stream.release.set()
        remaining = [event async for event in events]
        assert remaining[0] == {'type': 'delta', 'content': 'مرحبا'}
        assert remaining[-1] == {'type': 'done', 'answer': 'Hello مرحبا', 'model': 'test-model', 'usage': {'prompt_tokens': 3, 'completion_tokens': 2}}
        assert stream.closed
    asyncio.run(run())


@pytest.mark.parametrize('finish,fail,code', [('length', False, 'continuation_limit'), ('stop', True, 'model_unavailable')])
def test_partial_response_is_not_marked_complete(monkeypatch, finish, fail, code):
    async def run():
        stream = ModelStream(finish, fail)
        stream.release.set()
        install_model(monkeypatch, stream)
        events = llm_client.stream_chat(ChatRequest(message='Hello'))
        assert (await anext(events))['type'] == 'delta'
        with pytest.raises(llm_client.LLMUnavailableError) as caught:
            _ = [event async for event in events]
        assert caught.value.code == code
        assert stream.closed
    asyncio.run(run())


def test_cancelled_stream_closes_model_connection(monkeypatch):
    async def run():
        stream = ModelStream()
        install_model(monkeypatch, stream)
        events = llm_client.stream_chat(ChatRequest(message='Hello'))
        await anext(events)
        await events.aclose()
        assert stream.closed
    asyncio.run(run())


def test_secrets_split_across_chunks_are_redacted_before_display(monkeypatch):
    class SecretStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            for content in ['Safe text ', 'Bearer ', 'abcdef', 'ghijklmnop\n', 'token=', 'private-value\n',
                            '-----BE', 'GIN PRIVATE KEY-----\n', 'key-material\n', '-----END PRIVATE KEY-----\n']:
                yield ('data: ' + json.dumps({'choices': [{'delta': {'content': content}, 'finish_reason': None}]}) + '\n\n').encode()
            yield b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n'
    async def run():
        install_model(monkeypatch, SecretStream())
        events = [event async for event in llm_client.stream_chat(ChatRequest(message='Hello'))]
        displayed = ''.join(event['content'] for event in events if event['type'] == 'delta')
        assert 'Safe text' in displayed
        for secret in ['abcdef', 'private-value', 'key-material', 'BEGIN PRIVATE KEY']:
            assert secret not in displayed
        assert displayed.strip() == events[-1]['answer']
    asyncio.run(run())


def test_failed_saved_stream_releases_lock_without_saving_partial_reply(monkeypatch):
    async def choose(_request):
        return {'tool': 'reply'}
    async def prepare(_conversation_id, body):
        return None, ChatRequest(message=body.message)
    async def stream(_request):
        yield {'type': 'delta', 'content': 'Partial'}
        raise llm_client.LLMUnavailableError('Disconnected')
    def append(*_args):
        pytest.fail('Partial assistant reply must not be persisted as complete')
    monkeypatch.setattr(workspace_api, 'prepare_saved_chat', prepare)
    monkeypatch.setattr(workspace_api, 'choose_workspace_action', choose)
    monkeypatch.setattr(workspace_api, 'stream_chat', stream)
    monkeypatch.setattr(workspace_api, 'append_message', append)
    url = '/api/workspace/conversations/33333333-3333-3333-3333-333333333333/chat/stream'
    with TestClient(app) as client:
        for _ in range(2):
            response = client.post(url, json={'request_id': '11111111-1111-1111-1111-111111111111', 'message': 'Hello'})
            assert response.status_code == 200
            assert '"type": "delta"' in response.text
            assert '"type": "error"' in response.text
            assert '"type": "done"' not in response.text


def test_stream_route_reports_errors_without_discarding_deltas(monkeypatch):
    async def stream(_request):
        yield {'type': 'delta', 'content': 'Partial'}
        raise llm_client.LLMUnavailableError('Output limit reached', code='token_limit')
    monkeypatch.setattr('app.main.stream_chat', stream, raising=False)
    response = TestClient(app).post('/api/chat/stream', json={'message': 'Hello'})
    assert response.status_code == 200
    assert response.headers['content-type'].startswith('text/event-stream')
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
    assert events == [{'type': 'delta', 'content': 'Partial'}, {'type': 'error', 'code': 'token_limit', 'detail': 'Output limit reached'}]


def test_saved_stream_persists_only_completed_reply_and_replays_cache(monkeypatch):
    async def choose(_request):
        return {'tool': 'reply'}
    request_id = UUID('11111111-1111-1111-1111-111111111111')
    answer_id = uuid5(request_id, 'assistant')
    stored = []
    async def prepare(_conversation_id, body):
        return (stored[0] if stored else None), ChatRequest(message=body.message)
    async def stream(_request):
        yield {'type': 'delta', 'content': 'Hello'}
        assert stored == []
        yield {'type': 'done', 'answer': 'Hello', 'model': 'test', 'usage': {}}
    def append(_conversation_id, body):
        row = {'id': str(body.id), 'role': body.role, 'content': body.content, 'seq': 2, 'payload': body.payload}
        stored.append(row)
        return row
    monkeypatch.setattr(workspace_api, 'prepare_saved_chat', prepare, raising=False)
    monkeypatch.setattr(workspace_api, 'choose_workspace_action', choose)
    monkeypatch.setattr(workspace_api, 'stream_chat', stream, raising=False)
    monkeypatch.setattr(workspace_api, 'append_message', append)
    url = '/api/workspace/conversations/22222222-2222-2222-2222-222222222222/chat/stream'
    with TestClient(app) as client:
        first = client.post(url, json={'request_id': str(request_id), 'message': 'Hello'})
        assert first.status_code == 200
        events = [json.loads(line[6:]) for line in first.text.splitlines() if line.startswith('data: ')]
        assert events[0] == {'type': 'delta', 'content': 'Hello'}
        assert events[-1]['message']['id'] == str(answer_id)
        second = client.post(url, json={'request_id': str(request_id), 'message': 'Hello'})
        assert second.status_code == 200
        assert '"type": "done"' in second.text
        assert len(stored) == 1

