from typing import Literal
import re

from pydantic import BaseModel, Field, field_validator, model_validator


def _safe_project_path(value: str | None) -> str | None:
    if value is None:
        return value
    parts = value.split('/')
    if re.search(r'[:\\\x00-\x1f]', value) or any(part in ('', '.', '..') for part in parts):
        raise ValueError('file_path must be a safe relative project path')
    if any(re.fullmatch(r'node_modules|dist|build|\.git|\.ssh|\.aws|\.venv|venv|__pycache__|\.env(?:\..*)?|.*\.(?:pem|key)$|id_rsa|id_ed25519', part, re.I) for part in parts):
        raise ValueError('file_path points to an excluded or sensitive path')
    return value


class ContextFile(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    content: str = Field(max_length=50000)
    start_line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    reason: str | None = Field(default=None, max_length=80)
    rank: int | None = Field(default=None, ge=1, le=100)

    @field_validator('path')
    @classmethod
    def safe_path(cls, value: str) -> str:
        parts = value.split('/')
        if re.search(r'[:\\\x00-\x1f]', value) or any(p in ('', '.', '..') for p in parts):
            raise ValueError('Context requires a safe relative project path')
        if any(re.fullmatch(r'node_modules|dist|build|\.git|\.ssh|\.aws|\.venv|venv|__pycache__|\.env(?:\..*)?|id_rsa|id_ed25519', p, re.I) for p in parts):
            raise ValueError('Excluded context path')
        if not re.search(r'\.(?:[cm]?[jt]sx?|json|py|toml|ini|cfg|md|markdown|txt|rst|css|html)$', value, re.I):
            raise ValueError('Unsupported context file')
        return value


class ContextRequest(BaseModel):
    context_files: list[ContextFile] = Field(default_factory=list, max_length=12)

    @model_validator(mode='after')
    def bounded_context(self):
        if sum(len(file.content) for file in self.context_files) > 100000:
            raise ValueError('Related context exceeds size limit')
        return self


class HistoryMessage(BaseModel):
    role: Literal['user', 'assistant']
    content: str = Field(max_length=2000)


class ChatRequest(ContextRequest):
    history: list[HistoryMessage] = Field(default_factory=list, max_length=4)
    message: str = Field(min_length=1, max_length=12_000)
    file_path: str | None = Field(default=None, max_length=1_000)
    file_content: str | None = Field(default=None, max_length=250_000)

    @field_validator('file_path')
    @classmethod
    def safe_file_path(cls, value: str | None) -> str | None:
        return _safe_project_path(value)


class Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0


class ChatResponse(BaseModel):
    answer: str
    model: str
    usage: Usage


class AnalysisRequest(ContextRequest):
    file_path: str = Field(min_length=1, max_length=1_000)
    file_content: str = Field(min_length=1, max_length=250_000)

    @field_validator('file_path')
    @classmethod
    def safe_file_path(cls, value: str) -> str:
        return _safe_project_path(value) or value


class Finding(BaseModel):
    title: str
    severity: Literal["high", "medium", "low"]
    line: int | None = Field(default=None, ge=1)
    explanation: str
    suggestion: str


class AnalysisResponse(BaseModel):
    summary: str
    findings: list[Finding]
    model: str
    usage: Usage


class TestGenerationRequest(ContextRequest):
    file_path: str = Field(min_length=1, max_length=1_000)
    file_content: str = Field(min_length=1, max_length=250_000)
    test_kind: Literal["unit", "integration", "api", "regression"] = "unit"

    @field_validator('file_path')
    @classmethod
    def safe_file_path(cls, value: str) -> str:
        return _safe_project_path(value) or value


class TestGenerationResponse(BaseModel):
    test_code: str
    explanation: str
    model: str
    usage: Usage


class FailureAnalysisRequest(ContextRequest):
    failure_details: list[str] = Field(min_length=1, max_length=20)
    stdout: str = Field(default="", max_length=20_000)
    stderr: str = Field(default="", max_length=20_000)
    command: list[str] = Field(min_length=1, max_length=12)
    file_path: str | None = Field(default=None, max_length=1_000)
    file_content: str | None = Field(default=None, max_length=100_000)

    @field_validator("file_path")
    @classmethod
    def safe_file_path(cls, value: str | None) -> str | None:
        return _safe_project_path(value)


class FailureAnalysisResponse(BaseModel):
    summary: str
    likely_causes: list[str]
    next_steps: list[str]
    confidence: Literal["low", "medium", "high"]
    model: str
    usage: Usage
