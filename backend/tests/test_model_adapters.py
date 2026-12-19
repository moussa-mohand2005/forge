import asyncio
import struct

import httpx

from app import agent_service, model_status
from app.agents import AgentRequest
from app.model_adapters import lora_fields, model_label, uses_adapter
from app.model_artifact import gguf_general_type, inspect_model_artifact


def test_no_adapter_configured_sends_nothing(monkeypatch):
    monkeypatch.delenv("FORGE_LORA_PATH", raising=False)
    assert lora_fields("code-review") == {}
    assert model_label("qwen", "code-review") == "qwen"


def test_adapter_applies_per_agent_and_review_and_analysis_stay_base(monkeypatch):
    monkeypatch.setenv("FORGE_LORA_PATH", r"C:\models\forge-lora-v3-f16.gguf")
    monkeypatch.delenv("FORGE_ADAPTER_AGENTS", raising=False)
    for agent in ("debugging", "test-generation", "documentation", "devops"):
        assert lora_fields(agent) == {"lora": [{"id": 0, "scale": 1.0}]}
        assert model_label("qwen", agent) == "qwen + LoRA forge-lora-v3-f16"
    for agent in ("code-review", "code-analysis"):
        assert lora_fields(agent) == {"lora": [{"id": 0, "scale": 0.0}]}
        assert model_label("qwen", agent) == "qwen"


def test_adapter_agent_list_can_be_overridden(monkeypatch):
    monkeypatch.setenv("FORGE_LORA_PATH", "adapter.gguf")
    monkeypatch.setenv("FORGE_ADAPTER_AGENTS", "devops")
    assert uses_adapter("devops") and not uses_adapter("code-review")


def test_run_agent_sends_the_lora_selection(monkeypatch):
    monkeypatch.setenv("FORGE_LORA_PATH", "forge-lora-v3-f16.gguf")
    monkeypatch.delenv("FORGE_ADAPTER_AGENTS", raising=False)
    sent = []

    async def fake_completion(client, url, payload, model):
        sent.append(dict(payload))
        return {"choices": [{"message": {"content": "No issues found."}}], "model": "qwen",
                "usage": {"prompt_tokens": 5, "completion_tokens": 3}}

    monkeypatch.setattr(agent_service, "generate_completion", fake_completion)
    review = asyncio.run(agent_service.run_agent(AgentRequest(agent_id="code-review", task="Review this", code="x = 1")))
    debugging = asyncio.run(agent_service.run_agent(AgentRequest(agent_id="debugging", task="Explain this", code="x = 1")))
    analysis = asyncio.run(agent_service.run_agent(AgentRequest(agent_id="code-analysis", task="Analyse", code="x = 1")))
    assert sent[0]["lora"] == [{"id": 0, "scale": 0.0}]
    assert sent[1]["lora"] == [{"id": 0, "scale": 1.0}]
    assert sent[2]["lora"] == [{"id": 0, "scale": 0.0}]
    assert review["model"] == "qwen"
    assert debugging["model"] == "qwen + LoRA forge-lora-v3-f16"
    assert analysis["model"] == "qwen"


def _fake_gguf(path, general_type):
    def s(text):
        raw = text.encode()
        return struct.pack("<Q", len(raw)) + raw
    kvs = [("general.architecture", 8, s("qwen2")), ("general.alignment", 4, struct.pack("<I", 32)),
           ("general.type", 8, s(general_type))]
    body = b"GGUF" + struct.pack("<IQQ", 3, 0, len(kvs))
    for key, kind, value in kvs:
        body += s(key) + struct.pack("<I", kind) + value
    path.write_bytes(body)


def test_gguf_adapter_is_not_reported_as_a_loadable_model(tmp_path):
    adapter, model = tmp_path / "lora.gguf", tmp_path / "model.gguf"
    _fake_gguf(adapter, "adapter")
    _fake_gguf(model, "model")
    assert gguf_general_type(adapter) == "adapter"
    result = inspect_model_artifact(adapter)
    assert result["artifact_type"] == "gguf_lora_adapter" and result["ready_for_llama_server"] is False
    assert inspect_model_artifact(model)["artifact_type"] == "gguf"


def test_model_status_reports_loaded_adapters(monkeypatch):
    monkeypatch.setenv("FORGE_LORA_PATH", "forge-lora-v3-f16.gguf")
    monkeypatch.delenv("FORGE_ADAPTER_AGENTS", raising=False)

    def fake_get(url, timeout):
        request = httpx.Request("GET", url)
        if url.endswith("/lora-adapters"):
            return httpx.Response(200, json=[{"id": 0, "path": "C:/m/forge-lora-v3-f16.gguf", "scale": 0.0}], request=request)
        return httpx.Response(200, json={"data": [{"id": "qwen"}]}, request=request)

    monkeypatch.setattr(model_status.httpx, "get", fake_get)
    status = model_status.model_status()
    assert status.lora_adapters == [{"id": 0, "file": "forge-lora-v3-f16.gguf", "global_scale": 0.0}]
    assert "code-analysis" not in status.adapter_agents and "devops" in status.adapter_agents


def test_requests_without_a_choice_default_to_the_base_model(monkeypatch):
    from app.model_adapters import ensure_explicit_lora
    monkeypatch.setenv("FORGE_LORA_PATH", "forge-lora-v3-f16.gguf")
    chat = {"messages": []}
    ensure_explicit_lora(chat)
    assert chat["lora"] == [{"id": 0, "scale": 0.0}]
    chosen = {"messages": [], "lora": [{"id": 0, "scale": 1.0}]}
    ensure_explicit_lora(chosen)
    assert chosen["lora"] == [{"id": 0, "scale": 1.0}]
    monkeypatch.delenv("FORGE_LORA_PATH")
    plain = {"messages": []}
    ensure_explicit_lora(plain)
    assert "lora" not in plain
