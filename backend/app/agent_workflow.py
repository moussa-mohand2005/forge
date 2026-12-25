"""LangGraph router for the six specialist agents."""

from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from app.agent_service import run_agent
from app.agent_routing import choose_agent
from app.agents import AgentId, AgentRequest, AgentResult
from app.connector_context import ConnectorCall, read_connector_context
from app.observability import observed
from app.rag_service import AgentScope, prepare_agent


class AgentWorkflowRequest(BaseModel):
    rag: AgentScope | None = None
    task: str = Field(min_length=1, max_length=12_000)
    agent_id: AgentId | None = None
    file_path: str | None = Field(default=None, max_length=1_000)
    code: str | None = Field(default=None, max_length=250_000)
    diff: str | None = Field(default=None, max_length=250_000)
    language: str | None = Field(default=None, max_length=80)
    context: str | None = Field(default=None, max_length=100_000)
    connector_calls: list[ConnectorCall] = Field(default_factory=list, max_length=3)


class AgentWorkflowResponse(BaseModel):
    retrieval: dict | None = None
    selected_agent: AgentId
    steps: list[str]
    result: AgentResult


class AgentWorkflowState(TypedDict, total=False):
    retrieval: dict | None
    request: dict[str, Any]
    selected_agent: AgentId
    steps: list[str]
    result: dict[str, Any]


async def select_agent(task: str, explicit: AgentId | None) -> AgentId:
    if explicit:
        return explicit
    return await choose_agent(task)


async def _select_node(state: AgentWorkflowState) -> AgentWorkflowState:
    request = AgentWorkflowRequest.model_validate(state["request"])
    return {"selected_agent": await select_agent(request.task, request.agent_id), "steps": ["select_agent"]}


async def _run_node(state: AgentWorkflowState) -> AgentWorkflowState:
    request = AgentWorkflowRequest.model_validate(state["request"])
    context = request.context or ""
    steps = list(state["steps"])
    if request.connector_calls:
        evidence = await read_connector_context(request.connector_calls)
        context = context + "\n" + evidence
        if len(context) > 100_000:
            from app.errors import SafeAPIError
            raise SafeAPIError(422, "connector_context_limit", "Combined context exceeds the size limit.")
        steps.append("read_connectors")
    agent_request = AgentRequest(
        agent_id=state["selected_agent"],
        task=request.task,
        file_path=request.file_path,
        code=request.code,
        diff=request.diff,
        language=request.language,
        context=context or None,
    )
    retrieval = None
    if request.rag:
        agent_request, retrieval = await prepare_agent(agent_request, request.rag)
        steps.append("retrieve_context")
    result = await run_agent(agent_request)
    return {"retrieval": retrieval, "steps": [*steps, "run_agent"], "result": result}


def build_agent_graph():
    graph = StateGraph(AgentWorkflowState)
    graph.add_node("select_agent", _select_node)
    graph.add_node("run_agent", _run_node)
    graph.add_edge(START, "select_agent")
    graph.add_edge("select_agent", "run_agent")
    graph.add_edge("run_agent", END)
    return graph.compile()


@observed('workflow.agent')
async def run_agent_workflow(request: AgentWorkflowRequest) -> AgentWorkflowResponse:
    state = await build_agent_graph().ainvoke({"request": request.model_dump()})
    return AgentWorkflowResponse(
        retrieval=state.get("retrieval"),
        selected_agent=state["selected_agent"],
        steps=state["steps"],
        result=AgentResult.model_validate(state["result"]),
    )
