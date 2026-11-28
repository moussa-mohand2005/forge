"""Read-only llama-server connectivity probe; never sends an inference prompt."""

from __future__ import annotations

from pathlib import PureWindowsPath

import httpx
from pydantic import BaseModel, Field

from app.llm_client import DEFAULT_MODEL_NAME, LLAMA_SERVER_URL
from app.model_adapters import adapter_agents, adapter_path


class ModelStatus(BaseModel):
    status: str
    provider: str = "llama-server"
    configured_url: str
    models: list[str] = Field(default_factory=list)
    lora_adapters: list[dict[str, object]] = Field(default_factory=list)
    adapter_agents: list[str] = Field(default_factory=list)
    error: str | None = None
    local_only: bool = True


def probe_lora_adapters() -> list[dict[str, object]]:
    """Adapters llama-server really loaded (GET /lora-adapters): id, file name and global scale."""
    try:
        response = httpx.get(f"{LLAMA_SERVER_URL}/lora-adapters", timeout=2.0)
        response.raise_for_status()
        items = response.json()
    except (httpx.HTTPError, ValueError):
        return []
    adapters = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and "id" in item:
            adapters.append({"id": item.get("id"), "file": PureWindowsPath(str(item.get("path", ""))).name,
                             "global_scale": item.get("scale")})
    return adapters


def probe_model_server() -> dict[str, object]:
    try:
        response = httpx.get(f"{LLAMA_SERVER_URL}/v1/models", timeout=2.0)
        response.raise_for_status()
        payload = response.json()
        models = [str(item.get("id")) for item in payload.get("data", []) if isinstance(item, dict) and item.get("id")]
        adapters = probe_lora_adapters()
        return {"status": "connected", "models": models or [DEFAULT_MODEL_NAME], "lora_adapters": adapters,
                "adapter_agents": sorted(adapter_agents()) if adapters and adapter_path() else [], "error": None}
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as error:
        return {"status": "unavailable", "models": [], "error": type(error).__name__}


def model_status() -> ModelStatus:
    result = probe_model_server()
    return ModelStatus(configured_url=LLAMA_SERVER_URL, **result)
