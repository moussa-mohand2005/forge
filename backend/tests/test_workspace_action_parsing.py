import asyncio

import pytest

from app import workspace_actions
from app.errors import SafeAPIError
from app.schemas import ChatRequest
from app.workspace_actions import parse_action


def test_accepts_fenced_json_text_around_it_and_raw_newlines_in_strings():
    assert parse_action('```json\n{"tool": "reply"}\n```') == {"tool": "reply"}
    assert parse_action('Here is my choice: {"tool": "reply"} done') == {"tool": "reply"}
    raw = '{"tool": "file_changes", "summary": "s", "changes": [{"path": "a.py", "content": "def f():\n\treturn 1\n"}]}'
    assert parse_action(raw)["changes"][0]["content"] == "def f():\n\treturn 1\n"


def test_still_rejects_python_triple_quoted_content():
    # the live UI check (S4) got this from the model; it is not JSON and must not be guessed at
    with pytest.raises(SafeAPIError):
        parse_action('{"tool": "file_changes", "changes": [{"path": "a.py", "content": """x"""}]}')


def test_tool_choice_asks_llama_server_for_json(monkeypatch):
    seen = {}

    async def fake_complete_chat(request, max_tokens=2048, *, system_instruction=None, json_object=False):
        seen["json_object"] = json_object
        return {"answer": '{"tool": "reply"}'}

    monkeypatch.setattr(workspace_actions, "complete_chat", fake_complete_chat)
    action = asyncio.run(workspace_actions.choose_workspace_action(ChatRequest(message="hi", context_files=[])))
    assert action == {"tool": "reply"} and seen["json_object"] is True
