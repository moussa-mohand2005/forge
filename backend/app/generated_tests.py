"""Approved, temporary execution of generated tests through the Sandbox."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

import app.sandbox as sandbox
from app.sandbox import SandboxResult
from app.docker_sandbox import DockerSandboxRequest, run_docker_sandbox_async
from app.guarded_files import generated_file


class GeneratedTestRequest(BaseModel):
    workspace_path: str = Field(min_length=1, max_length=1_000)
    test_path: str = Field(min_length=1, max_length=1_000)
    test_code: str = Field(min_length=1, max_length=100_000)
    runner: Literal["npm", "pytest"] = "npm"
    approved: bool = False
    coverage: bool = False
    timeout_seconds: int = Field(default=120, ge=1, le=120)

    @field_validator("test_path")
    @classmethod
    def safe_test_path(cls, value: str) -> str:
        path = Path(value)
        if path.is_absolute() or "\x00" in value or "\\" in value or any(part in {"", ".", ".."} for part in path.parts):
            raise ValueError("test_path must be a safe relative path")
        if not any(value.lower().endswith(suffix) for suffix in (".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx", ".py")):
            raise ValueError("Unsupported generated test extension")
        return value

    @model_validator(mode="after")
    def compatible_runner(self):
        is_python = self.test_path.lower().endswith(".py")
        if self.runner == "npm" and is_python:
            raise ValueError("npm runner requires a TypeScript test file")
        if self.runner == "pytest" and not is_python:
            raise ValueError("pytest runner requires a Python test file")
        return self


class GeneratedTestResult(SandboxResult):
    generated_test_path: str


def _command_for(request: GeneratedTestRequest, temporary_path: Path, workspace: Path) -> list[str]:
    relative = temporary_path.relative_to(workspace).as_posix()
    if request.runner == "pytest":
        return ["pytest", relative, "--cov=.", "--cov-report=term-missing"] if request.coverage else ["pytest", relative]
    command = ["npm", "test", "--", "--run", relative]
    if request.coverage:
        command.append("--coverage")
    return command


async def run_generated_test(request: GeneratedTestRequest) -> GeneratedTestResult:
    if not request.approved:
        raise ValueError('Human approval is required to run generated tests')
    workspace = sandbox._resolve_workspace(request.workspace_path)
    target = workspace / request.test_path
    if not target.parent.is_dir():
        raise ValueError("The generated test parent directory does not exist")
    parent = target.parent.resolve(strict=True)
    if not parent.is_relative_to(workspace):
        raise ValueError('Generated test parent must remain inside the selected workspace')

    suffix = "".join(target.suffixes) or ".test.ts"
    name = f"test_forge_generated_{uuid.uuid4().hex}{suffix}" if request.runner == 'pytest' else f".forge-generated-{uuid.uuid4().hex}{suffix}"
    with generated_file(workspace, parent, name, request.test_code) as temporary_path:
        sandbox_result = await run_docker_sandbox_async(
            DockerSandboxRequest(
                workspace_path=request.workspace_path,
                command=_command_for(request, temporary_path, workspace),
                timeout_seconds=request.timeout_seconds,
                approved=True,
            )
        )
        return GeneratedTestResult(
            **sandbox_result.model_dump(),
            generated_test_path=request.test_path,
        )
