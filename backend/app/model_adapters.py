"""Per-agent LoRA selection for the fine-tuned Forge adapter.

llama-server is started with the adapter loaded but not applied
(``--lora <file> --lora-init-without-apply``), so every request runs on the base
model unless it asks for the adapter. Agent requests opt in per agent:

- debugging, test-generation, documentation and devops use the adapter (scale 1.0);
- code-review stays on the base model (scale 0.0): a local 10-diff check found
  six issue verdicts with the base model and none with the adapter;
- code-analysis stays on the base model (scale 0.0): the fine-tuned model
  missed almost all vulnerable functions (docs/section3-training-2026-11-23.md);
- chat, file analysis and other JSON endpoints never send the field and keep the
  base model, whose prompts the adapter was not trained on.

Configuration (set by scripts/start-forge.ps1 -LoraPath):
- FORGE_LORA_PATH: path of the adapter GGUF loaded by llama-server (id 0);
- FORGE_ADAPTER_AGENTS: optional comma list overriding the default agent set.
"""
from __future__ import annotations

import os
from pathlib import Path, PureWindowsPath

DEFAULT_ADAPTER_AGENTS = ("debugging", "test-generation", "documentation", "devops")


def adapter_path() -> str:
    return os.getenv("FORGE_LORA_PATH", "").strip()


def adapter_agents() -> frozenset[str]:
    raw = os.getenv("FORGE_ADAPTER_AGENTS")
    if raw is None:
        return frozenset(DEFAULT_ADAPTER_AGENTS)
    return frozenset(item.strip() for item in raw.split(",") if item.strip())


def uses_adapter(agent_id: str) -> bool:
    return bool(adapter_path()) and agent_id in adapter_agents()


def lora_fields(agent_id: str) -> dict[str, object]:
    """Request fields selecting the adapter for this agent; empty when no adapter is configured."""
    if not adapter_path():
        return {}
    return {"lora": [{"id": 0, "scale": 1.0 if uses_adapter(agent_id) else 0.0}]}


def ensure_explicit_lora(payload: dict) -> None:
    """Default every request to the base model when an adapter is loaded.

    llama-server b10999 applies a loaded adapter to requests that carry no ``lora`` field,
    even with --lora-init-without-apply (verified 23/11/2026), so requests that did not choose
    the adapter (chat, file analysis, JSON tasks) state scale 0 explicitly.
    """
    if adapter_path() and "lora" not in payload:
        payload["lora"] = [{"id": 0, "scale": 0.0}]


def adapter_name() -> str:
    path = adapter_path()
    if not path:
        return ""
    # a Windows path must give the same name on any OS (CI runs on Linux)
    return Path(PureWindowsPath(path).name).stem


def model_label(model: str, agent_id: str) -> str:
    """Model identity reported to the user: base model name, plus the adapter when it was applied."""
    return f"{model} + LoRA {adapter_name()}" if uses_adapter(agent_id) else model
