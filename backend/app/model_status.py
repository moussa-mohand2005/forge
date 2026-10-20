"""Read-only llama-server connectivity probe; never sends an inference prompt."""

from __future__ import annotations

import httpx
from pydantic import BaseModel, Field

from app.llm_client import DEFAULT_MODEL_NAME, LLAMA_SERVER_URL


class ModelStatus(BaseModel):
    status: str
    provider: str = "llama-server"
    configured_url: str
    models: list[str] = Field(default_factory=list)
    error: str | None = None
    local_only: bool = True


def probe_model_server() -> dict[str, object]:
    try:
        response = httpx.get(f"{LLAMA_SERVER_URL}/v1/models", timeout=2.0)
        response.raise_for_status()
        payload = response.json()
        models = [str(item.get("id")) for item in payload.get("data", []) if isinstance(item, dict) and item.get("id")]
        return {"status": "connected", "models": models or [DEFAULT_MODEL_NAME], "error": None}
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as error:
        return {"status": "unavailable", "models": [], "error": type(error).__name__}


def model_status() -> ModelStatus:
    result = probe_model_server()
    return ModelStatus(configured_url=LLAMA_SERVER_URL, **result)
