"""LangGraph workflow for safe read-only project inspection."""

from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.git_ci import CIPlanRequest, GitInspectRequest, build_ci_plan, build_git_review_context, inspect_git
from app.quality import QualityScanRequest, scan_quality
from app.project_manifest import ProjectManifestRequest, build_manifest
from app.security_audit import SecurityAuditRequest, audit_security


class WorkflowState(TypedDict, total=False):
    workspace_path: str
    nodes: list[str]
    artifacts: dict[str, Any]
    status: str
    approval_required: bool


def _git_status_node(state: WorkflowState) -> WorkflowState:
    result = inspect_git(GitInspectRequest(workspace_path=state["workspace_path"], operation="status"))
    review = build_git_review_context(state["workspace_path"])
    return {
        "nodes": [*state.get("nodes", []), "git_status"],
        "artifacts": {**state.get("artifacts", {}), "git_status": result.model_dump(), "git_review": review.model_dump()},
    }


def _ci_plan_node(state: WorkflowState) -> WorkflowState:
    result = build_ci_plan(CIPlanRequest(workspace_path=state["workspace_path"]))
    return {
        "nodes": [*state.get("nodes", []), "ci_plan"],
        "artifacts": {**state.get("artifacts", {}), "ci_plan": result.model_dump()},
        "status": "completed",
        "approval_required": False,
    }


def _quality_scan_node(state: WorkflowState) -> WorkflowState:
    result = scan_quality(QualityScanRequest(workspace_path=state["workspace_path"]))
    return {
        "nodes": [*state.get("nodes", []), "quality_scan"],
        "artifacts": {**state.get("artifacts", {}), "quality_scan": result.model_dump()},
        "status": "completed",
        "approval_required": False,
    }


def _project_manifest_node(state: WorkflowState) -> WorkflowState:
    result = build_manifest(ProjectManifestRequest(workspace_path=state["workspace_path"]))
    return {
        "nodes": [*state.get("nodes", []), "project_manifest"],
        "artifacts": {**state.get("artifacts", {}), "project_manifest": result.model_dump()},
        "status": "completed",
        "approval_required": False,
    }


def _security_audit_node(state: WorkflowState) -> WorkflowState:
    result = audit_security(SecurityAuditRequest(workspace_path=state["workspace_path"]))
    return {
        "nodes": [*state.get("nodes", []), "security_audit"],
        "artifacts": {**state.get("artifacts", {}), "security_audit": result.model_dump()},
        "status": "completed",
        "approval_required": False,
    }


def build_inspection_graph():
    graph = StateGraph(WorkflowState)
    graph.add_node("git_status", _git_status_node)
    graph.add_node("ci_plan", _ci_plan_node)
    graph.add_node("quality_scan", _quality_scan_node)
    graph.add_node("security_audit", _security_audit_node)
    graph.add_node("project_manifest", _project_manifest_node)
    graph.add_edge(START, "git_status")
    graph.add_edge("git_status", "ci_plan")
    graph.add_edge("ci_plan", "quality_scan")
    graph.add_edge("quality_scan", "security_audit")
    graph.add_edge("security_audit", "project_manifest")
    graph.add_edge("project_manifest", END)
    return graph.compile()


def run_inspection_workflow(workspace_path: str) -> WorkflowState:
    graph = build_inspection_graph()
    return graph.invoke({"workspace_path": workspace_path, "nodes": [], "artifacts": {}})
