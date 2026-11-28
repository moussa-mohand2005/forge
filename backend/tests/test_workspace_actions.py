import asyncio
import json
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app import workspace_api
from app.errors import SafeAPIError
from app.main import app
from app.schemas import ChatRequest
from app import workspace_actions


CONVERSATION = UUID('22222222-2222-2222-2222-222222222222')


@pytest.mark.parametrize('answer', [
    'not JSON', '{"tool":"unknown"}', '{"tool":[]}',
    '{"tool":"file_changes","changes":[]}',
])
def test_invalid_model_tool_choice_fails_closed(monkeypatch, answer):
    async def complete(request, max_tokens, **kwargs):
        return {'answer': answer, 'model': 'test-model', 'usage': {}}
    monkeypatch.setattr(workspace_actions, 'complete_chat', complete)
    with pytest.raises(SafeAPIError) as caught:
        asyncio.run(workspace_actions.choose_workspace_action(ChatRequest(message='Do it')))
    assert caught.value.code == 'invalid_model_action'


def install_decision(monkeypatch, root, decision):
    async def choose(request):
        return decision
    monkeypatch.setattr(workspace_api, 'choose_workspace_action', choose, raising=False)
    monkeypatch.setattr(workspace_api, 'conversation_root', lambda _: root)


def test_model_selected_file_tool_creates_file_even_without_keyword(monkeypatch, tmp_path):
    install_decision(monkeypatch, tmp_path, {
        'tool': 'file_changes', 'summary': 'Fibonacci function',
        'changes': [{'path': 'fibonacci.py', 'content': 'def fibonacci(n):\n    return n\n'}],
    })
    result = asyncio.run(workspace_api.workspace_file_reply(CONVERSATION, ChatRequest(message='انشيء لي ملف بايثون')))
    assert (tmp_path / 'fibonacci.py').read_text() == 'def fibonacci(n):\n    return n\n'
    assert result['proposal']['applied'] is True
    assert 'fibonacci.py' in result['answer']


def test_model_reply_choice_does_not_write_despite_create_word(monkeypatch, tmp_path):
    install_decision(monkeypatch, tmp_path, {'tool': 'reply'})
    result = asyncio.run(workspace_api.workspace_file_reply(CONVERSATION, ChatRequest(message='Explain how to create a file, do not create it.')))
    assert result is None
    assert list(tmp_path.iterdir()) == []


def test_existing_file_requires_confirmation(monkeypatch, tmp_path):
    target = tmp_path / 'fibonacci.py'
    target.write_text('original')
    install_decision(monkeypatch, tmp_path, {
        'tool': 'file_changes', 'summary': 'Update function',
        'changes': [{'path': 'fibonacci.py', 'content': 'replacement'}],
    })
    result = asyncio.run(workspace_api.workspace_file_reply(CONVERSATION, ChatRequest(
        message='Improve this', file_path='fibonacci.py', file_content='original')))
    assert target.read_text() == 'original'
    assert not result['proposal'].get('applied', False)
    assert result['proposal']['changes'][0]['expected_version'] is not None


@pytest.mark.parametrize('path', ['../escape.py', '.env', '/outside.py'])
def test_model_file_tool_cannot_bypass_path_safety(monkeypatch, tmp_path, path):
    install_decision(monkeypatch, tmp_path, {
        'tool': 'file_changes', 'summary': 'Create', 'changes': [{'path': path, 'content': 'unsafe'}],
    })
    with pytest.raises(SafeAPIError):
        asyncio.run(workspace_api.workspace_file_reply(CONVERSATION, ChatRequest(message='Do it')))
    assert list(tmp_path.iterdir()) == []


def test_saved_stream_delivers_and_caches_created_file_result(monkeypatch, tmp_path):
    install_decision(monkeypatch, tmp_path, {
        'tool': 'file_changes', 'summary': 'Create', 'changes': [{'path': 'new.py', 'content': 'print(1)'}],
    })
    stored = []
    async def prepare(_, body):
        return (stored[0] if stored else None), ChatRequest(message=body.message)
    def append(_, body):
        row = {'id': str(body.id), 'seq': 2, 'role': body.role, 'content': body.content, 'payload': body.payload}
        stored.append(row)
        return row
    async def no_chat(_):
        pytest.fail('A file action must not be turned into a text-only answer')
        yield
    monkeypatch.setattr(workspace_api, 'prepare_saved_chat', prepare)
    monkeypatch.setattr(workspace_api, 'append_message', append)
    monkeypatch.setattr(workspace_api, 'stream_chat', no_chat)
    url = f'/api/workspace/conversations/{CONVERSATION}/chat/stream'
    with TestClient(app) as client:
        body = {'request_id': '11111111-1111-1111-1111-111111111111', 'message': 'صايب ليا ملف'}
        first = client.post(url, json=body)
        events = [json.loads(line[6:]) for line in first.text.splitlines() if line.startswith('data: ')]
        assert events[-1]['type'] == 'done'
        assert events[-1]['message']['payload']['proposal']['applied'] is True
        assert (tmp_path / 'new.py').read_text() == 'print(1)'
        assert client.post(url, json=body).text == first.text
        assert len(stored) == 1


def test_generated_file_with_security_finding_is_not_auto_created(monkeypatch, tmp_path):
    install_decision(monkeypatch, tmp_path, {
        'tool': 'file_changes', 'summary': 'Expression runner',
        'changes': [{'path': 'runner.py', 'content': 'def run(expr):\n    return eval(expr)\n'}],
    })
    result = asyncio.run(workspace_api.workspace_file_reply(CONVERSATION, ChatRequest(message='create runner.py')))
    assert not (tmp_path / 'runner.py').exists()
    assert result['proposal'].get('applied') is not True
    assert result['proposal']['safety_findings'][0]['title'] == 'Dynamic eval execution'
    assert 'approval' in result['answer'].lower()
