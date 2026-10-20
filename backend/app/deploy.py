"""Read-only deployment planning; no build, push, or publish command is run."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

import app.sandbox as sandbox


class DeployPlanRequest(BaseModel):
    workspace_path: str = Field(min_length=1, max_length=1_000)


class DeployPlanResult(BaseModel):
    status: Literal["completed"] = "completed"
    workspace_path: str
    targets: list[str] = Field(default_factory=list)
    checks: list[list[str]] = Field(default_factory=list)
    proposed_commands: list[list[str]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    approval_required: bool = True
    mutating: Literal[False] = False


def build_deploy_plan(request: DeployPlanRequest) -> DeployPlanResult:
    workspace = sandbox._resolve_workspace(request.workspace_path)
    targets: list[str] = []
    checks: list[list[str]] = []
    proposed_commands: list[list[str]] = []
    warnings: list[str] = []

    package_path = workspace / "package.json"
    if package_path.is_file():
        try:
            package = json.loads(package_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            warnings.append("package.json could not be parsed")
        else:
            scripts = package.get("scripts", {})
            if isinstance(scripts, dict):
                if isinstance(scripts.get("test"), str):
                    checks.append(["npm", "test"])
                if isinstance(scripts.get("build"), str):
                    targets.append("node")
                    checks.append(["npm", "run", "build"])
                    proposed_commands.append(["npm", "run", "build"])
                if isinstance(scripts.get("start"), str):
                    proposed_commands.append(["npm", "start"])
                elif isinstance(scripts.get("preview"), str):
                    proposed_commands.append(["npm", "run", "preview"])

    dockerfile = workspace / "Dockerfile"
    if dockerfile.is_file():
        targets.append("docker")
        proposed_commands.append(["docker", "build", "."])

    if (workspace / "docker-compose.yml").is_file() or (workspace / "docker-compose.yaml").is_file():
        if "docker" not in targets:
            targets.append("docker")
        proposed_commands.append(["docker", "compose", "up", "--build"])

    if (workspace / ".github" / "workflows").is_dir():
        targets.append("github-actions")
        warnings.append("GitHub Actions workflow detected; review permissions and secrets before publishing.")

    if not targets:
        warnings.append("No deployment artifacts were detected; deployment was not proposed.")
    warnings.append("This is a read-only plan. Human approval is required before any build, push, or publish command.")
    return DeployPlanResult(
        workspace_path=str(workspace.relative_to(sandbox.PROJECT_ROOT)) or ".",
        targets=sorted(set(targets)),
        checks=checks,
        proposed_commands=proposed_commands,
        warnings=warnings,
    )
