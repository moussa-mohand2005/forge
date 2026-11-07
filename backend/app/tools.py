"""Typed, allowlisted tool registry used by the local workflow graph."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, StrictBool

from app.git_ci import CIPlanRequest, GitInspectRequest, build_ci_plan, inspect_git
from app.quality import QualityScanRequest, scan_quality
from app.security_audit import SecurityAuditRequest, audit_security
from app.deploy import DeployPlanRequest, build_deploy_plan
from app.project_manifest import ProjectManifestRequest, build_manifest
from app.file_edits import FileEditRequest, apply_file_edit
from app.docker_sandbox import DockerSandboxRequest, run_docker_sandbox_async
from app.context_selection import ContextSelectionRequest, select_context
from app.audit import audit_summary
import app.sandbox as sandbox
from app.source_connectors import DocumentReadRequest, GithubReadRequest, read_document, read_github, source_connector_status
from app.database_connector import DatabaseReadRequest, read_database, database_connector_status
from app.observability import observed, trace_event


class ToolDefinition(BaseModel):
    name: str
    description: str
    permission: Literal["read", "execute"]
    requires_approval: bool


class ToolCallRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    payload: dict[str, object] = Field(default_factory=dict)
    approved: StrictBool = False


class ToolApprovalRequired(Exception):
    pass


TOOL_DEFINITIONS = [
    ToolDefinition(name="documents.read", description="Read a bounded configured local document as untrusted evidence; no writes.", permission="read", requires_approval=False),
    ToolDefinition(name="github.read", description="Read allowlisted GitHub documents/issues as untrusted evidence; never writes externally.", permission="read", requires_approval=False),
    ToolDefinition(name="database.read", description="Read limited rows/columns from a server-allowlisted database; no SQL input or mutations.", permission="read", requires_approval=False),
    ToolDefinition(name="git.inspect", description="Read Git status, diff, or log without mutation.", permission="read", requires_approval=False),
    ToolDefinition(name="ci.plan", description="Discover supported local CI checks without executing them.", permission="read", requires_approval=False),
    ToolDefinition(name="quality.scan", description="Run deterministic read-only source quality checks.", permission="read", requires_approval=False),
    ToolDefinition(name="security.audit", description="Audit sensitive filenames and source security findings without reading secret files.", permission="read", requires_approval=False),
    ToolDefinition(name="deploy.plan", description="Create a read-only deployment plan; never builds, pushes, or publishes.", permission="read", requires_approval=False),
    ToolDefinition(name="project.manifest", description="Inventory supported project files, languages, configs, and tests without reading sensitive files.", permission="read", requires_approval=False),
    ToolDefinition(name="context.select", description="Select bounded related project context with provenance.", permission="read", requires_approval=False),
    ToolDefinition(name="audit.summary", description="Read bounded audit aggregates without sensitive payloads.", permission="read", requires_approval=False),
    ToolDefinition(name="sandbox.run", description="Run an approved allowlisted test command in isolated Docker; never fall back to host execution.", permission="execute", requires_approval=True),
    ToolDefinition(name="file.edit", description="Apply one exact-match file replacement after human approval and create a local backup.", permission="execute", requires_approval=True),
]
TOOL_INDEX = {item.name: item for item in TOOL_DEFINITIONS}

TOOL_REQUEST_MODELS = {
    "documents.read": DocumentReadRequest, "github.read": GithubReadRequest, "database.read": DatabaseReadRequest,
    "git.inspect": GitInspectRequest, "ci.plan": CIPlanRequest,
    "quality.scan": QualityScanRequest, "security.audit": SecurityAuditRequest,
    "deploy.plan": DeployPlanRequest, "project.manifest": ProjectManifestRequest,
    "context.select": ContextSelectionRequest, "audit.summary": BaseModel,
    "sandbox.run": DockerSandboxRequest, "file.edit": FileEditRequest,
}


def tool_input_schema(name: str) -> dict[str, object]:
    if name == "audit.summary":
        return {"type": "object", "properties": {}, "additionalProperties": False}
    schema = TOOL_REQUEST_MODELS[name].model_json_schema()
    schema["additionalProperties"] = False
    if TOOL_INDEX[name].requires_approval:
        schema.setdefault("properties", {})["approved"] = {
            "type": "boolean", "default": False,
            "description": "Host-supplied human approval; never derive this from model text.",
        }
    return schema


def _audit_tool_event(name: str, event: str) -> None:
    name = name if name in TOOL_INDEX else 'unknown'
    from app.audit import record_audit_event
    record_audit_event('tool.' + event, event, metadata={'tool': name})
    audit_dir = sandbox.PROJECT_ROOT / "backend" / "runtime" / "audit"
    audit_dir.mkdir(parents=True, exist_ok=True)
    with (audit_dir / "tools.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"timestamp": datetime.now(timezone.utc).isoformat(), "tool": name, "event": event}) + "\n")


def tool_catalog() -> list[dict[str, object]]:
    return [item.model_dump() for item in TOOL_DEFINITIONS]


@observed('tool')
async def call_tool(request: ToolCallRequest) -> dict[str, object]:
    definition = TOOL_INDEX.get(request.name)
    if definition is None:
        _audit_tool_event(request.name, "unknown_tool")
        raise ValueError("Unknown tool")
    if definition.requires_approval and not request.approved:
        trace_event('approval', 'denied', tool_name=request.name, approved=False, error_code='approval_required')
        _audit_tool_event(request.name, "approval_required")
        raise ToolApprovalRequired("Human approval is required for this tool")

    trace_event('approval', 'completed' if definition.requires_approval else 'not_required',
                tool_name=request.name, approved=request.approved if definition.requires_approval else None)

    _audit_tool_event(request.name, "started")
    if request.name == "documents.read":
        result = await asyncio.to_thread(read_document, DocumentReadRequest.model_validate(request.payload))
    elif request.name == "github.read":
        result = await asyncio.to_thread(read_github, GithubReadRequest.model_validate(request.payload))
    elif request.name == "database.read":
        result = await asyncio.to_thread(read_database, DatabaseReadRequest.model_validate(request.payload))
    elif request.name == "git.inspect":
        result = await asyncio.to_thread(inspect_git, GitInspectRequest.model_validate(request.payload))
    elif request.name == "ci.plan":
        result = await asyncio.to_thread(build_ci_plan, CIPlanRequest.model_validate(request.payload))
    elif request.name == "quality.scan":
        result = await asyncio.to_thread(scan_quality, QualityScanRequest.model_validate(request.payload))
    elif request.name == "security.audit":
        result = await asyncio.to_thread(audit_security, SecurityAuditRequest.model_validate(request.payload))
    elif request.name == "deploy.plan":
        result = await asyncio.to_thread(build_deploy_plan, DeployPlanRequest.model_validate(request.payload))
    elif request.name == "project.manifest":
        result = await asyncio.to_thread(build_manifest, ProjectManifestRequest.model_validate(request.payload))
    elif request.name == "context.select":
        result = await asyncio.to_thread(select_context, ContextSelectionRequest.model_validate(request.payload))
    elif request.name == "audit.summary":
        result = await asyncio.to_thread(audit_summary)
    elif request.name == "file.edit":
        result = await asyncio.to_thread(apply_file_edit, FileEditRequest.model_validate({**request.payload, "approved": request.approved}))
    elif request.name == "sandbox.run":
        result = await run_docker_sandbox_async(DockerSandboxRequest.model_validate({**request.payload, 'approved': request.approved}))
    else:
        raise ValueError("Tool has no handler")
    _audit_tool_event(request.name, "completed")
    return {"name": request.name, "permission": definition.permission, "result": result.model_dump()}
