"""Deterministic bounded context selection; no model calls."""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.context_imports import python_dependencies
from app.schemas import _safe_project_path


ContextMode = Literal["compact", "full"]
CONTEXT_LIMITS = {"compact": (6, 60_000), "full": (12, 100_000)}


def _context_path(value: str) -> str:
    if not 1 <= len(value) <= 1000:
        raise ValueError('Invalid context path length')
    _safe_project_path(value)
    if re.search(r'\.(?:pem|key|p12|pfx|exe|dll|bin|png|jpe?g|gif|webp|ico|pdf|zip|gz|7z|rar|mp4|mp3|woff2?|ttf)$', value, re.I):
        raise ValueError('Unsupported or sensitive context path')
    return value


class ContextCandidate(BaseModel):
    path: str = Field(min_length=1, max_length=1_000)
    content: str = Field(max_length=100_000)
    kind: Literal["source", "test", "config", "documentation"] = "source"
    imported_by: list[str] = Field(default_factory=list, max_length=12)

    @field_validator('path')
    @classmethod
    def safe_path(cls, value: str) -> str:
        return _context_path(value)

    @field_validator('imported_by')
    @classmethod
    def safe_importers(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(_context_path(value) for value in values))

    @field_validator('content')
    @classmethod
    def text_only(cls, value: str) -> str:
        if '\x00' in value:
            raise ValueError('Binary context is unsupported')
        return value


class SelectedContext(BaseModel):
    path: str
    content: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    reason: Literal["local_import", "related_test", "same_stem", "project_config", "nearby_source"]
    rank: int = Field(ge=1)


class ContextSelectionRequest(BaseModel):
    selected_file: str = Field(min_length=1, max_length=1_000)
    selected_content: str = Field(default="", max_length=250_000)
    candidates: list[ContextCandidate] = Field(default_factory=list, max_length=24)
    mode: ContextMode = "compact"

    @field_validator('selected_file')
    @classmethod
    def safe_selected_file(cls, value: str) -> str:
        return _context_path(value)


class ContextSelectionResult(BaseModel):
    items: list[SelectedContext] = Field(default_factory=list)
    omitted: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    mode: ContextMode


def _imports(content: str) -> set[str]:
    return set(re.findall(r"(?:from\s+|import\s*\(?\s*|require\s*\(\s*)['\"](\.[^'\"]+)['\"]", content))


def _base_path(source: str, specifier: str) -> str | None:
    parts = list(PurePosixPath(source).parent.parts)
    for part in specifier.split("/"):
        if part in {"", "."}:
            continue
        if part == "..":
            if not parts:
                return None
            parts.pop()
        else:
            parts.append(part)
    return "/".join(parts)


def _reason(selected_file: str, candidate: ContextCandidate, import_paths: set[str], resolved: set[str]) -> tuple[int, str]:
    candidate_stem = str(PurePosixPath(candidate.path).with_suffix(""))
    selected_stem = str(PurePosixPath(selected_file).with_suffix(""))
    if candidate.path in resolved:
        return 0, "local_import"
    for specifier in import_paths:
        base = _base_path(selected_file, specifier)
        source_base = re.sub(r'\.[cm]?js$', '', base or '')
        if base and (candidate.path == base or candidate_stem == base or
                     PurePosixPath(candidate.path).suffix in {'.ts', '.tsx', '.js', '.jsx', '.mts', '.cts', '.mjs', '.cjs'}
                     and candidate_stem in {source_base, source_base + '/index'}):
            return 0, "local_import"
    if candidate.kind == "test" or ".test." in candidate.path or ".spec." in candidate.path:
        return 1, "related_test"
    if candidate.kind == "config" or PurePosixPath(candidate.path).name in {"package.json", "tsconfig.json", "pyproject.toml", "vite.config.ts", "vite.config.js", "pytest.ini"}:
        return 3, "project_config"
    if candidate_stem == selected_stem:
        return 2, "same_stem"
    return 4, "nearby_source"


def _chunks(candidate: ContextCandidate, reason: str, rank: int, max_chars: int, warnings: list[str]) -> list[SelectedContext]:
    lines = candidate.content.splitlines()
    if any(len(line) > 12_000 for line in lines):
        warnings.append(f"{candidate.path}: minified_or_long_line")
        return []
    output: list[SelectedContext] = []
    start = 0
    while start < len(lines) and sum(len(item.content) for item in output) < max_chars:
        current: list[str] = []
        size = 0
        end = start
        while end < len(lines) and size + len(lines[end]) + (1 if current else 0) <= 12_000:
            current.append(lines[end])
            size += len(lines[end]) + (1 if current else 0)
            end += 1
        content = "\n".join(current)
        if content and sum(len(item.content) for item in output) + len(content) <= max_chars:
            output.append(SelectedContext(path=candidate.path, content=content, start_line=start + 1, end_line=end, reason=reason, rank=rank))
        start = max(end, start + 1)
    if output and output[-1].end_line < len(lines):
        warnings.append(f'{candidate.path}: partial_context (line ranges shown)')
    return output


def select_context(request: ContextSelectionRequest) -> ContextSelectionResult:
    max_items, max_chars = CONTEXT_LIMITS[request.mode]
    warnings: list[str] = []
    omitted: list[str] = []
    import_paths = set() if PurePosixPath(request.selected_file).suffix == '.py' else _imports(request.selected_content)
    resolved = python_dependencies(request.selected_file, request.selected_content,
                                   {candidate.path for candidate in request.candidates}, warnings)
    distances = {request.selected_file: 0, **{path: 1 for path in resolved}}
    for _ in request.candidates:
        changed = False
        for candidate in request.candidates:
            parents = [distances[importer] for importer in candidate.imported_by if importer in distances]
            if parents and min(parents) + 1 < distances.get(candidate.path, 1000):
                distances[candidate.path] = min(parents) + 1
                changed = True
        if not changed:
            break
    resolved.update(distances.keys() - {request.selected_file})
    ranked = sorted(
        ((_reason(request.selected_file, candidate, import_paths, resolved)[0], candidate) for candidate in request.candidates if candidate.path != request.selected_file),
        key=lambda item: (item[0], distances.get(item[1].path, 1), item[1].path),
    )
    items: list[SelectedContext] = []
    for _, candidate in ranked:
        if len(items) >= max_items:
            omitted.append(f"{candidate.path}: item limit")
            continue
        _, reason = _reason(request.selected_file, candidate, import_paths, resolved)
        chunks = _chunks(candidate, reason, len(items) + 1, max_chars - sum(len(item.content) for item in items), warnings)
        if not chunks:
            if not any(warning.startswith(f"{candidate.path}:") for warning in warnings):
                omitted.append(f"{candidate.path}: no bounded chunk")
            continue
        included = []
        for chunk in chunks:
            if len(items) >= max_items:
                omitted.append(f"{candidate.path}: item limit")
                break
            items.append(chunk.model_copy(update={"rank": len(items) + 1}))
            included.append(chunk)
        if included and included[-1].end_line < len(candidate.content.splitlines()):
            warnings.append(f'{candidate.path}: partial_context (line ranges shown)')
    return ContextSelectionResult(items=items, omitted=omitted, warnings=sorted(set(warnings))[:100], mode=request.mode)


async def select_retrieved_context(request, spans, client, base_url, *, answer_tokens=2048, mode="compact", render=None):
    """Fit an RRF prefix without replacing attachments, dropping history or shrinking the reply."""
    import httpx
    from app.llm_client import build_messages
    from app.model_output import LLMUnavailableError
    from app.rag_hybrid import mode_for
    from app.schemas import ChatRequest, ContextFile
    from app.token_budget import check_budget

    if not 1 <= answer_tokens <= 8192 or mode not in ("compact", "full"):
        raise ValueError("Invalid context settings")
    max_items, max_chars = CONTEXT_LIMITS[mode]
    files = list(request.context_files)
    size = sum(len(f.content) for f in files)
    candidates = []
    omitted = []
    for span in spans:
        path = span["path"]
        if (path == request.file_path and request.file_content) or any(f.path == path for f in files):
            omitted.append((path, "already_attached"))
            continue
        if len(files) + len(candidates) >= max_items or size + len(span["content"]) > max_chars:
            omitted.append((path, "context_limit"))
            continue
        try:
            item = ContextFile(
                path=_context_path(path), content=span["content"], start_line=span["start_line"],
                end_line=span["end_line"], rank=len(candidates) + 1, reason="rrf:" + mode_for([span])
            )
        except ValueError:
            omitted.append((path, "unsupported_context"))
            continue
        candidates.append((span, item))
        size += len(item.content)

    async def measure(count):
        selected = files + [item for _, item in candidates[:count]]
        chat = ChatRequest(**{**request.model_dump(), "context_files": selected})
        messages = (render or build_messages)(chat)
        if messages is None:
            return None
        payload = {"messages": list(messages), "max_tokens": answer_tokens}
        try:
            budget = await check_budget(client, base_url, payload)
        except LLMUnavailableError as exc:
            if exc.code == "context_too_large":
                return None
            raise
        if payload["max_tokens"] != answer_tokens or payload["messages"] != messages:
            return None
        return budget

    # Usually one measurement suffices. Bisect only when the full prefix is too large.
    count = len(candidates)
    budget = None
    status = "ready"
    try:
        budget = await measure(count)
        if budget is None:
            low, high = 0, count - 1
            while low <= high:
                mid = (low + high) // 2
                trial = await measure(mid)
                if trial is None:
                    high = mid - 1
                else:
                    count, budget, low = mid, trial, mid + 1
            if budget is None:
                status = "context_too_large"
    except (httpx.HTTPError, LLMUnavailableError):
        status = "tokenizer_unavailable"
        budget = None
    if budget is None:
        count = 0
    omitted.extend((s["path"], "token_limit" if budget else status) for s, _ in candidates[count:])
    used = [s for s, _ in candidates[:count]]
    if not used and budget:
        status = "no_evidence" if not spans else "no_context_selected"
    return dict(status=status, mode=mode_for(used), budget=budget, omitted=omitted,
                context_files=[item.model_dump() for _, item in candidates[:count]])
