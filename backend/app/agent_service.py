"""Inference adapter for the six agent prompts."""
import httpx
import time

from app.agents import AgentRequest, build_agent_prompt
from app.llm_client import DEFAULT_MODEL_NAME, LLAMA_SERVER_URL, inference_http_error
from app.command_safety import destructive_command_findings, with_safety_notice
from app.model_adapters import lora_fields, model_label
from app.model_output import LLMUnavailableError
from app.security import redact_sensitive_text
from app.telemetry import record_inference
from app.inference import generate_completion
from app.observability import observed


@observed('agent.inference')
async def run_agent(request: AgentRequest) -> dict[str, object]:
    started = time.perf_counter()
    generation_budget = 4096 if request.agent_id == 'test-generation' else 2048
    payload = {
        "messages": build_agent_prompt(request),
        "temperature": 0.1,
        "max_tokens": generation_budget,
        "stream": False,
        **lora_fields(request.agent_id),
    }
    try:
        async with httpx.AsyncClient(timeout=300.0) as client:
            data = await generate_completion(client, LLAMA_SERVER_URL, payload, DEFAULT_MODEL_NAME)
    except LLMUnavailableError:
        record_inference('agent', DEFAULT_MODEL_NAME, {}, round((time.perf_counter() - started) * 1000), 'failed')
        raise
    except httpx.TimeoutException as error:
        record_inference("agent", DEFAULT_MODEL_NAME, {}, round((time.perf_counter() - started) * 1000), "failed")
        raise LLMUnavailableError("Qwen took too long to respond. Retry with a shorter request.", code="model_timeout", status_code=504) from error
    except httpx.RequestError as error:
        record_inference("agent", DEFAULT_MODEL_NAME, {}, round((time.perf_counter() - started) * 1000), "failed")
        raise LLMUnavailableError("Qwen is unavailable. Start llama-server on port 8080.") from error
    except httpx.HTTPStatusError as error:
        record_inference("agent", DEFAULT_MODEL_NAME, {}, round((time.perf_counter() - started) * 1000), "failed")
        raise inference_http_error(error) from error

    try:
        choice = data["choices"][0]
        answer = choice["message"]["content"]
        usage = data.get("usage", {})
        counts = {name: usage.get(name, 0) for name in ("prompt_tokens", "completion_tokens")}
        if not isinstance(answer, str) or not answer.strip() or any(type(value) is not int or value < 0 for value in counts.values()):
            raise ValueError("invalid agent response")
    except (KeyError, IndexError, TypeError, ValueError) as error:
        record_inference("agent", DEFAULT_MODEL_NAME, {}, round((time.perf_counter() - started) * 1000), "failed")
        raise LLMUnavailableError("Qwen returned an unexpected agent response.") from error
    result = {
        "agent_id": request.agent_id,
        "status": "completed",
        "result": redact_sensitive_text(answer.strip()),
        "model": model_label(data.get("model", DEFAULT_MODEL_NAME), request.agent_id),
        "usage": counts,
    }
    safety = destructive_command_findings(result["result"])
    if safety:
        result["result"] = with_safety_notice(result["result"], safety)
        result["safety_flags"] = safety
    record_inference("agent", result["model"], result["usage"], round((time.perf_counter() - started) * 1000), result["status"])
    return result
