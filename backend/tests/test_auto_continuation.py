import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import llm_client
from app.main import app
from app.schemas import ChatRequest


def install_responses(monkeypatch, replies, capacity=8192, token_count=100):
    calls = []
    templates = []
    original = httpx.AsyncClient
    def handler(request):
        body = json.loads(request.content) if request.content else {}
        if request.url.path == '/props':
            return httpx.Response(200, json={'default_generation_settings': {'n_ctx': capacity}})
        if request.url.path == '/apply-template':
            templates.append(body)
            return httpx.Response(200, json={'prompt': 'formatted'})
        if request.url.path == '/tokenize':
            count = token_count(templates[-1]) if callable(token_count) else token_count
            return httpx.Response(200, json={'tokens': [1] * count})
        calls.append(body)
        if body.get('continue_final_message') and body.get('add_generation_prompt', True):
            return httpx.Response(400, json={'error': {'message': 'Cannot set both add_generation_prompt and continue_final_message to true.'}})
        index = min(len(calls) - 1, len(replies) - 1)
        content, finish = replies[index]
        usage = {'prompt_tokens': 100, 'completion_tokens': 10}
        if body.get('stream'):
            chunks = [
                {'choices': [{'delta': {'content': content}, 'finish_reason': None}]},
                {'model': 'fixture', 'choices': [{'delta': {}, 'finish_reason': finish}]},
                {'choices': [], 'usage': usage},
            ]
            data = ''.join('data: ' + json.dumps(chunk) + '\n\n' for chunk in chunks) + 'data: [DONE]\n\n'
            return httpx.Response(200, text=data, headers={'Content-Type': 'text/event-stream'})
        return httpx.Response(200, json={'model': 'fixture', 'choices': [{'message': {'content': content}, 'finish_reason': finish}], 'usage': usage})
    monkeypatch.setattr(llm_client.httpx, 'AsyncClient', lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setattr(llm_client, 'record_inference', lambda *args: None)
    return calls, templates


def test_stream_continues_automatically_and_keeps_one_final_answer(monkeypatch):
    calls, templates = install_responses(monkeypatch, [('Hello wor', 'length'), ('ld! مرحبا', 'stop')])
    async def run():
        events = [event async for event in llm_client.stream_chat(ChatRequest(message='Explain'))]
        assert ''.join(event['content'] for event in events if event['type'] == 'delta') == 'Hello world! مرحبا'
        assert [event['type'] for event in events].count('done') == 1
        assert events[-1]['answer'] == 'Hello world! مرحبا'
        assert events[-1]['usage'] == {'prompt_tokens': 200, 'completion_tokens': 20}
    asyncio.run(run())
    assert len(calls) == 2
    assert calls[0]['max_tokens'] == 2048
    assert calls[1]['messages'][-1] == {'role': 'assistant', 'content': 'Hello wor'}
    assert calls[1]['continue_final_message'] is True
    assert templates[-1]['continue_final_message'] is True


def test_json_test_code_is_joined_before_validation(monkeypatch):
    calls, _ = install_responses(monkeypatch, [
        ('{"test_code":"it(\\"adds\\", () => expect(1 + ', 'length'),
        ('2).toBe(3));","explanation":"Checks addition."}', 'stop'),
    ])
    response = TestClient(app).post('/api/tests/generate', json={'file_path': 'src/add.ts', 'file_content': 'export const add = (a,b) => a+b;'})
    assert response.status_code == 200
    assert response.json()['test_code'] == (
        "import { expect, it } from 'vitest';\n"
        'it("adds", () => expect(1 + 2).toBe(3));'
    )
    assert calls[0]['max_tokens'] == 1024
    assert len(calls) == 2


def test_regular_chat_continues_without_losing_whitespace(monkeypatch):
    calls, _ = install_responses(monkeypatch, [('One\n\n', 'length'), ('Two.', 'stop')])
    response = TestClient(app).post('/api/chat', json={'message': 'Explain'})
    assert response.status_code == 200
    assert response.json()['answer'] == 'One\n\nTwo.'
    assert len(calls) == 2


@pytest.mark.parametrize('finish', ['content_filter', None])
def test_non_token_interruptions_are_never_auto_retried(monkeypatch, finish):
    calls, _ = install_responses(monkeypatch, [('Partial', finish)])
    response = TestClient(app).post('/api/chat', json={'message': 'Explain'})
    assert response.status_code == 503
    assert len(calls) == 1


def test_repeated_truncation_stops_after_four_generation_rounds(monkeypatch):
    calls, _ = install_responses(monkeypatch, [('More text ', 'length')])
    response = TestClient(app).post('/api/chat', json={'message': 'Explain'})
    assert response.status_code == 503
    assert response.json()['code'] == 'continuation_limit'
    assert len(calls) == 4


def test_empty_continuation_is_rejected_instead_of_claiming_completion(monkeypatch):
    calls, _ = install_responses(monkeypatch, [('Partial', 'length'), ('', 'stop')])
    response = TestClient(app).post('/api/chat', json={'message': 'Explain'})
    assert response.status_code == 503
    assert len(calls) == 2


def test_old_history_is_removed_to_make_room_but_selected_code_is_kept(monkeypatch):
    def count(template):
        return 2000 if len(template['messages']) > 2 else 100
    calls, _ = install_responses(monkeypatch, [('Complete.', 'stop')], capacity=3072, token_count=count)
    response = TestClient(app).post('/api/chat', json={
        'message': 'Explain', 'file_path': 'src/a.ts', 'file_content': 'export const important = 42;',
        'history': [{'role': 'user', 'content': 'old question'}, {'role': 'assistant', 'content': 'old answer'}],
    })
    assert response.status_code == 200
    assert len(calls[0]['messages']) == 2
    assert 'export const important = 42;' in calls[0]['messages'][-1]['content']
    assert calls[0]['max_tokens'] == 2048


def test_continuation_context_is_counted_before_second_generation(monkeypatch):
    def count(template):
        return 3100 if template.get('continue_final_message') else 100
    calls, _ = install_responses(monkeypatch, [('Partial ', 'length'), ('Never generated', 'stop')], capacity=3072, token_count=count)
    response = TestClient(app).post('/api/chat', json={'message': 'Explain'})
    assert response.status_code == 503
    assert response.json()['code'] == 'context_too_large'
    assert len(calls) == 1


def test_agent_test_generation_uses_larger_budget_and_continues(monkeypatch):
    calls, _ = install_responses(monkeypatch, [('```ts\nit(', 'length'), ("'works', () => {});\n```", 'stop')])
    response = TestClient(app).post('/api/agents/run', json={'agent_id': 'test-generation', 'task': 'Generate tests', 'code': 'export const x=1;'})
    assert response.status_code == 200
    assert response.json()['status'] == 'completed'
    assert response.json()['result'] == "```ts\nit('works', () => {});\n```"
    assert calls[0]['max_tokens'] == 4096
    assert len(calls) == 2


def test_stream_sends_partial_text_before_requesting_continuation(monkeypatch):
    calls, _ = install_responses(monkeypatch, [('First part ', 'length'), ('second part.', 'stop')])
    async def run():
        events = llm_client.stream_chat(ChatRequest(message='Explain'))
        assert await anext(events) == {'type': 'delta', 'content': 'First part '}
        assert len(calls) == 1
        remaining = [event async for event in events]
        assert remaining[-1]['answer'] == 'First part second part.'
        assert len(calls) == 2
    asyncio.run(run())


def test_stream_cancellation_between_rounds_does_not_request_more_tokens(monkeypatch):
    calls, _ = install_responses(monkeypatch, [('First part ', 'length'), ('Never requested', 'stop')])
    async def run():
        events = llm_client.stream_chat(ChatRequest(message='Explain'))
        assert (await anext(events))['type'] == 'delta'
        assert (await anext(events))['type'] == 'continuation'
        await events.aclose()
        assert len(calls) == 1
    asyncio.run(run())


def test_secrets_split_between_continuations_stay_redacted(monkeypatch):
    install_responses(monkeypatch, [('Safe Bearer abc', 'length'), ('defghijklmnop\nDone.', 'stop')])
    async def run():
        events = [event async for event in llm_client.stream_chat(ChatRequest(message='Explain'))]
        text = ''.join(event['content'] for event in events if event['type'] == 'delta')
        assert text == 'Safe Bearer [REDACTED]\nDone.'
        assert events[-1]['answer'] == text
    asyncio.run(run())
