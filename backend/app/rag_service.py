"""Workspace-scoped retrieval shared by saved chat and LangGraph."""

import asyncio
from hashlib import sha256
from time import perf_counter
import re
from typing import Literal
from uuid import UUID

import httpx
from pydantic import BaseModel, Field, model_validator

from app.context_selection import select_retrieved_context
from app.database import database
from app.errors import SafeAPIError
from app.observability import trace_event
from app.llm_client import LLAMA_SERVER_URL
from app.schemas import ChatRequest, ContextFile, _safe_project_path


class Scope(BaseModel):
    scope: Literal["project", "current", "files"]
    paths: list[str] = Field(default_factory=list, max_length=24)
    opened: str | None = Field(None, max_length=1000)

    @model_validator(mode="after")
    def validate_scope(self):
        _safe_project_path(self.opened)
        for path in self.paths:
            _safe_project_path(path)
            if len(path) > 1000:
                raise ValueError("Invalid path")
        if self.scope == "current" and not self.opened:
            raise ValueError("Select an open file")
        if self.scope == "files" and not self.paths:
            raise ValueError("Select at least one file")
        return self

    def allowed(self):
        if self.scope == "current":
            return [self.opened]
        return self.paths if self.scope == "files" else None


class AgentScope(Scope):
    project_id: UUID


def current_digests(root, paths):
    from app.rag_sources import sources

    if not paths:
        return {}
    return {path: sha256(text.encode()).hexdigest() for path, text in sources(root, paths)}


def can_replay(root, scope, metadata):
    """An idempotent retry may arrive after edits or a change in scope."""
    if not scope or not isinstance(metadata, dict) or scope.scope != metadata.get("scope"):
        return False
    refs = metadata.get("sources")
    if not isinstance(refs, list) or len(refs) > 12:
        return False
    paths = scope.allowed()
    for ref in refs:
        if not isinstance(ref, dict) or not isinstance(ref.get("path"), str):
            return False
        if paths is not None and ref["path"] not in paths:
            return False
    current = current_digests(root, {ref["path"] for ref in refs})
    return all(ref["path"] in current and current[ref["path"]] == ref.get("digest") for ref in refs)


def lookup(project_id, scope, question):
    from app.rag_hybrid import retrieve

    paths = scope.allowed()
    opened = scope.opened if paths is None or scope.opened in paths else None
    with database() as db:
        report = retrieve(db, project_id, question, paths=paths, opened=opened, k=10)
        # Embedding can be slow. Recheck access and content after the engines finish.
        if report["results"]:
            from app.workspace_files import root_path
            from app.rag_hybrid import mode_for

            root = root_path(
                db.execute("SELECT path FROM forge.projects WHERE id=%s", (project_id,)).fetchone()["path"]
            )
            requested = {
                s["path"]
                for s in report["results"]
                if s["project_id"] == project_id and (paths is None or s["path"] in paths)
            }
            current = current_digests(root, requested)
            report["results"] = [
                s
                for s in report["results"]
                if s["project_id"] == project_id and current.get(s["path"]) == s["digest"]
            ]
            report["mode"] = mode_for(report["results"])
        return report


def record_retrieval(started, mode, spans, budget=None, *, failed=False):
    ids = sorted({chunk["id"] for span in spans for chunk in span["chunks"] if "id" in chunk})
    details = dict(
        mode=mode,
        chunk_ids=ids,
        prompt_tokens=(budget or {}).get("input_tokens", 0),
        answer_reserve=(budget or {}).get("answer_tokens"),
    )
    trace_event(
        "retrieval",
        "failed" if failed else "completed",
        duration_ms=(perf_counter() - started) * 1000,
        details=details,
    )


def references(report, files):
    digests = {s["path"]: s["digest"] for s in report["results"]}
    return [
        dict(path=f["path"], start_line=f["start_line"], end_line=f["end_line"], digest=digests[f["path"]])
        for f in files
    ]


def project_evidence(spans, scope, question):
    """Avoid treating demonstration implementations as production behavior."""
    if scope.scope != "project" or re.search(
        r"\b(examples?|demos?|fixtures?|samples?|exemples?|مثال)\b", question, re.I
    ):
        return spans
    names = set(re.findall(r"\w+", question.casefold()))

    def relevant(span):
        if not re.search(r"(^|/)(examples?|demos?|fixtures?|samples?)/", span["path"], re.I):
            return True
        return (
            span["path"] == scope.opened
            or span["path"].casefold() in question.casefold()
            or any(c.get("symbol", "").split(".")[-1].casefold() in names for c in span["chunks"])
        )

    candidates = [s for s in spans if relevant(s)] or spans
    if re.search(
        r"\b(function|method|class|implementation|fonction|دالة)\b", question, re.I
    ) and not re.search(r"\b(docs?|documentation|readme)\b", question, re.I):
        implementations = [
            s for s in candidates if s["path"].endswith((".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"))
        ]
        if implementations:
            return implementations
    return candidates


def agent_context(agent, files):
    import json

    if not files:
        return agent
    evidence = json.dumps([f.model_dump() for f in files], ensure_ascii=False).replace("<", "\\u003c")
    return agent.model_copy(update={"context": (agent.context or "") + "\nRepository excerpts:\n" + evidence})


async def prepare(project_id, scope, chat, agent=None):
    started = perf_counter()
    report = await asyncio.to_thread(lookup, project_id, scope, chat.message)
    spans = project_evidence(report["results"], scope, chat.message)
    render = None
    if agent:
        from app.agents import build_agent_prompt

        # Preserve fused order inside each specialist's preferred evidence group.
        from app.rag_graph import TEST_PATH

        def priority(span):
            path = span["path"].lower()
            if agent.agent_id in ("test-generation", "debugging"):
                return bool(TEST_PATH.search(path))
            if agent.agent_id == "documentation":
                return path.endswith((".md", ".markdown", ".rst"))
            if agent.agent_id == "devops":
                return any(part in path for part in ("deploy", "pipeline", "docker", "workflow", "ci/"))
            return path == agent.file_path or not TEST_PATH.search(path)

        spans = sorted(spans, key=priority, reverse=True)

        def render(request):
            enriched = agent_context(agent, request.context_files)
            if len(enriched.context or "") > 100000:
                return None
            return build_agent_prompt(enriched)

    async with httpx.AsyncClient(timeout=10, trust_env=False) as client:
        selected = await select_retrieved_context(chat, spans, client, LLAMA_SERVER_URL, render=render)
    invalid = selected["status"] in {"tokenizer_unavailable", "context_too_large"}
    keys = {(f["path"], f["start_line"], f["end_line"]) for f in selected["context_files"]}
    used = [s for s in spans if (s["path"], s["start_line"], s["end_line"]) in keys]
    record_retrieval(
        started,
        selected["mode"],
        used,
        selected["budget"],
        failed=invalid
        or bool(report["engines"])
        and all(e["status"] == "failed" for e in report["engines"].values()),
    )
    if invalid:
        raise SafeAPIError(
            503, selected["status"], "Cannot fit the request with Qwen. Check the model or shorten the input."
        )
    metadata = dict(
        mode=selected["mode"],
        status=selected["status"],
        scope=scope.scope,
        failed=[name for name, state in report["engines"].items() if state["status"] == "failed"],
        sources=references(report, selected["context_files"]),
    )
    files = [ContextFile(**item) for item in selected["context_files"]]
    if agent:
        return agent_context(agent, files), metadata
    return chat.model_copy(update={"context_files": [*chat.context_files, *files]}), metadata


async def prepare_agent(agent, scope):
    chat = ChatRequest(message=agent.task, file_path=agent.file_path, file_content=agent.code)
    return await prepare(scope.project_id, scope, chat, agent)
