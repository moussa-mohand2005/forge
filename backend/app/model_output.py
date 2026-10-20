"""Validate model output, not its semantic correctness or execution safety."""
import json
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from app.security import redact_sensitive_text


class LLMUnavailableError(Exception):
    """Inference did not produce a complete, usable response."""

    def __init__(self, message: str, code: str = 'model_unavailable', status_code: int = 503):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


Text = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]


class StrictOutput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class ModelFinding(StrictOutput):
    title: Text
    severity: Literal["high", "medium", "low"]
    line: int | None = Field(default=None, ge=1)
    explanation: Text
    suggestion: Text


class ModelAnalysis(StrictOutput):
    summary: Text
    findings: list[ModelFinding]


class ModelTests(StrictOutput):
    test_code: Text
    explanation: Text


class ModelFailureAnalysis(StrictOutput):
    summary: Text
    likely_causes: list[Text] = Field(min_length=1, max_length=8)
    next_steps: list[Text] = Field(min_length=1, max_length=8)
    confidence: Literal["low", "medium", "high"]


def unfence(text: str) -> str:
    candidate = text.strip()
    if candidate.startswith("```"):
        match = re.fullmatch(r"```[^\n]*\n(.*?)\n?```", candidate, re.DOTALL)
        if not match:
            raise LLMUnavailableError("Qwen returned an incomplete code fence. Please retry.")
        return match.group(1).strip()
    return candidate


def parse_structured(text: str, schema: type[StrictOutput]) -> dict:
    try:
        return schema.model_validate(json.loads(unfence(text))).model_dump()
    except (ValueError, TypeError, ValidationError) as error:
        raise LLMUnavailableError("Qwen returned invalid structured output. Please retry.") from error


def complete_output(data: object, default_model: str) -> tuple[str, dict]:
    try:
        choice = data["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise LLMUnavailableError(
                "Qwen did not finish its response (possibly the token limit). "
                "No partial result was accepted; reduce context or adjust the output budget."
                , code='token_limit' if choice.get('finish_reason') == 'length' else 'incomplete_response', status_code=503
            )
        answer = choice["message"]["content"]
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("Empty content")
        usage = data.get("usage", {})
        counts = {name: usage.get(name, 0) for name in ("prompt_tokens", "completion_tokens")}
        if any(type(value) is not int or value < 0 for value in counts.values()):
            raise ValueError("Invalid token counts")
        model = data.get("model", default_model)
        if not isinstance(model, str) or not model.strip():
            raise ValueError("Invalid model")
        return redact_sensitive_text(answer.strip()), {"model": model, "usage": counts}
    except (KeyError, IndexError, AttributeError, TypeError, ValueError) as error:
        raise LLMUnavailableError("Qwen returned an unexpected response format. Please retry.") from error


def analysis_output(text: str, source: str) -> dict:
    result = parse_structured(text, ModelAnalysis)
    line_count = len(source.splitlines())
    if any(finding["line"] is not None and finding["line"] > line_count for finding in result["findings"]):
        raise LLMUnavailableError("Qwen referenced a line outside the supplied file. Please retry.")
    return result


def tests_output(text: str) -> dict:
    result = parse_structured(text, ModelTests)
    code = unfence(result["test_code"])
    if not code or code.lstrip().startswith(("{", "[")):
        raise LLMUnavailableError("Qwen returned an empty test or a JSON wrapper instead of test code.")
    result["test_code"] = code
    return result


def failure_analysis_output(text: str) -> dict:
    return parse_structured(text, ModelFailureAnalysis)
