# Forge Completion Before Fine-tuning Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Finish the deterministic backend, frontend, security, orchestration, and end-to-end platform work so that fine-tuning is the last model-dependent engineering phase.

**Architecture:** Extend the existing FastAPI/React application through five sequential vertical slices. Deterministic project intelligence and context selection feed the current tokenizer gate and model clients; shared safe errors and audit events protect every route; Git, CI, telemetry, and frontend views consume typed services; a model-free verifier proves the platform behavior without requiring a browser, Docker engine, or live Qwen server.

**Tech Stack:** Python 3.11+, FastAPI, Pydantic v2, Python `ast`, pytest, LangGraph, React 19, TypeScript 5.7, Vite 6, Vitest 5, PowerShell 7, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-09-22-project-completion-before-finetuning-design.md`

## Global Constraints

- Fine-tuning, dataset work, model-weight changes, and training downloads are outside this plan.
- All source, comments, diffs, generated tests, test output, and external text are untrusted data.
- Never read excluded, generated, dependency, binary, symlinked, oversized, or sensitive files.
- `backend/app/token_budget.py` and the llama-server tokenizer remain the final pre-inference capacity gate.
- Git inspection stays read-only; push, reset, checkout, remote mutation, package installation, and deploy execution remain disabled.
- Sandbox execution and exact-match file edits continue to require explicit human approval.
- API errors never expose prompts, source, stack traces, environment variables, or credentials.
- Verification must not call a model, open a browser, download data, or require a running Docker engine.
- Browser automation remains excluded unless the user explicitly requests it.
- Code and identifiers are written in English; user-facing prose may remain in the existing project language.
- This workspace is not a Git repository. Do not initialize Git. Each task ends with verified commands and a checklist entry instead of a commit.

## File Structure

### New backend modules

- `backend/app/project_intelligence.py` — bounded Python and JavaScript/TypeScript symbol extraction.
- `backend/app/context_selection.py` — deterministic candidate chunking, ranking, provenance, and compact/full modes.
- `backend/app/errors.py` — stable safe API error model and FastAPI exception handlers.
- `backend/app/audit.py` — bounded, redacted audit-event writer and summary reader.

### Existing backend modules to extend

- `backend/app/project_manifest.py` — frameworks, direct dependencies, symbols, warnings, and hard resource bounds.
- `backend/app/schemas.py` — context provenance fields accepted by all inference requests.
- `backend/app/main.py` — thin context, audit, and error endpoints plus shared handlers.
- `backend/app/git_ci.py` — bounded read-only review context and stronger CI-plan discovery.
- `backend/app/workflow.py` — non-Git-safe inspection graph and Git review artifacts.
- `backend/app/tools.py` — typed `context.select` and `audit.summary` read-only tools plus shared audit use.
- `backend/app/telemetry.py` — route, agent, and tool aggregate fields without payload capture.

### Frontend units

- `frontend/src/utils/projectContext.ts` — safe local candidate discovery only.
- `frontend/src/utils/contextSummary.ts` — pure formatting for manifest and selected-context provenance.
- `frontend/src/components/ProjectIntelligenceSummary.tsx` — project structure and framework summary.
- `frontend/src/components/ContextProvenance.tsx` — selected chunks, line ranges, and reasons.
- `frontend/src/components/OperationalSummary.tsx` — metrics, audit summary, and safe request IDs.
- `frontend/src/services/forgeApi.ts` and `frontend/src/types.ts` — mirror the new backend contracts.
- `frontend/src/EditorWorkspace.tsx` — orchestrate the existing VS Code-like layout without duplicating a dashboard.

### Verification and delivery files

- `backend/tests/test_project_intelligence.py`
- `backend/tests/test_context_selection.py`
- `backend/tests/test_api_errors.py`
- `backend/tests/test_audit.py`
- `backend/tests/test_security_controls.py`
- `backend/tests/test_platform_completion_e2e.py`
- `frontend/src/utils/contextSummary.test.ts`
- `frontend/src/services/forgeApi.test.ts`
- `scripts/check-doc-links.py`
- `scripts/security-smoke.py`
- `scripts/verify-project.ps1`
- `.github/workflows/ci.yml`
- `checklist_llm_software_engineering_project_ar.md`

## Review Focus

1. Malformed or adversarial source/config files must yield bounded warnings without aborting a manifest; Task 2 pins this with malformed `package.json`, invalid Python, oversized files, symlinks, and expired scan-budget tests.
2. Very long or single-line files must not create inaccurate line ranges or unbounded context; Task 3 pins chunk boundaries, maximum characters, deterministic ordering, and minified-file warnings.
3. Exceptions containing source text, tokens, or secrets must return only a safe code, detail, and request ID; Task 5 pins 422, 409, 503, and unexpected 500 responses.
4. A valid project without `.git` must complete the inspection workflow instead of failing at the first node; Task 8 pins both Git and non-Git graph paths.
5. Missing Qwen or Docker must be reported as external blockers while deterministic verification still succeeds; Task 11 pins unavailable-model, malformed-model, missing-engine, and timeout scenarios.

---

### Task 1: Bounded source-structure extraction

**Files:**
- Create: `backend/app/project_intelligence.py`
- Create: `backend/tests/test_project_intelligence.py`

**Interfaces:**
- Produces `ProjectSymbol(kind, name, line, end_line)`, `StructureExtraction(symbols, warnings, truncated)`, and `extract_structure(path: str, language: str, content: str, max_symbols: int = 100) -> StructureExtraction`.
- Python parsing uses `ast`; JavaScript/TypeScript parsing recognizes imports, named functions, classes, and Express-style HTTP endpoints without executing source.

- [ ] **Step 1: Write failing extraction tests.**

```python
def test_extracts_python_symbols_with_one_based_lines():
    source = "from fastapi import FastAPI\napp = FastAPI()\n\n@app.get('/health')\ndef health():\n    return {}\n"
    result = extract_structure("app.py", "Python", source)
    assert [(item.kind, item.name, item.line) for item in result.symbols] == [
        ("import", "fastapi.FastAPI", 1),
        ("endpoint", "GET /health", 4),
        ("function", "health", 5),
    ]

def test_javascript_symbol_limit_is_fail_closed():
    source = "\n".join(f"export function f{i}() {{}}" for i in range(120))
    result = extract_structure("src/api.ts", "TypeScript", source, max_symbols=10)
    assert len(result.symbols) == 10
    assert result.truncated is True
```

- [ ] **Step 2: Run the focused tests and confirm the missing module failure.**

Run: `python -m pytest backend/tests/test_project_intelligence.py -q`

Expected: FAIL because `app.project_intelligence` does not exist.

- [ ] **Step 3: Implement the typed extraction service.**

Use these exact public models and signature:

```python
SymbolKind = Literal["import", "function", "class", "endpoint"]

class ProjectSymbol(BaseModel):
    kind: SymbolKind
    name: str = Field(min_length=1, max_length=300)
    line: int = Field(ge=1)
    end_line: int = Field(ge=1)

class StructureExtraction(BaseModel):
    symbols: list[ProjectSymbol] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    truncated: bool = False
```

Expose `extract_structure(path: str, language: str, content: str, max_symbols: int = 100) -> StructureExtraction`; dispatch Python to an `ast` visitor, JavaScript/TypeScript to bounded line-pattern extraction, and unsupported languages to an empty `StructureExtraction`.

Invalid syntax returns `symbols=[]` and one warning containing only the relative path and parser category. Clamp names to 300 characters and never include source excerpts in warnings.

- [ ] **Step 4: Run focused and existing manifest tests.**

Run: `python -m pytest backend/tests/test_project_intelligence.py backend/tests/test_project_manifest.py -q`

Expected: PASS.

- [ ] **Step 5: Record completion evidence.**

Add one checked checklist entry naming both test files and their passing count. Do not initialize Git.

### Task 2: Structural project manifest, frameworks, and dependencies

**Files:**
- Modify: `backend/app/project_manifest.py`
- Modify: `backend/tests/test_project_manifest.py`
- Modify: `frontend/src/types.ts`

**Interfaces:**
- Consumes `extract_structure()` from Task 1.
- Produces `DetectedFramework(name, evidence)`, `ProjectDependency(name, source)`, `ManifestFile.symbols`, and `ProjectManifest.frameworks`, `dependencies`, and `warnings`.

- [ ] **Step 1: Add failing manifest contract tests.**

```python
def test_manifest_detects_framework_dependencies_and_symbols(workspace):
    (workspace / "package.json").write_text('{"dependencies":{"react":"^19.0.0","fastify":"4.0.0"}}')
    (workspace / "src").mkdir()
    (workspace / "src" / "api.ts").write_text("import Fastify from 'fastify';\nexport function start() {}")
    result = build_manifest(ProjectManifestRequest(workspace_path=relative(workspace)))
    assert {item.name for item in result.frameworks} >= {"React", "Fastify"}
    assert {item.name for item in result.dependencies} >= {"react", "fastify"}
    api_file = next(item for item in result.files if item.path == "src/api.ts")
    assert any(symbol.name == "start" and symbol.line == 2 for symbol in api_file.symbols)

def test_manifest_warns_and_continues_on_malformed_inputs(workspace, monkeypatch):
    (workspace / "package.json").write_text("{broken")
    (workspace / "broken.py").write_text("def broken(:")
    result = build_manifest(ProjectManifestRequest(workspace_path=relative(workspace)))
    assert result.files_scanned == 2
    assert len(result.warnings) == 2
```

Also add tests proving symlinks, `.env`, `node_modules`, binary files, and files above `MAX_FILE_BYTES` are never read. Patch `time.monotonic()` to prove the two-second scan budget sets `truncated=True` and a bounded warning.

- [ ] **Step 2: Run the manifest tests and confirm contract failures.**

Run: `python -m pytest backend/tests/test_project_manifest.py -q`

Expected: FAIL because the new fields are absent.

- [ ] **Step 3: Extend the manifest with hard limits.**

Define:

```python
MAX_FILES = 500
MAX_FILE_BYTES = 2_000_000
MAX_STRUCTURE_FILES = 200
MAX_TOTAL_SOURCE_BYTES = 10_000_000
MAX_SYMBOLS_PER_FILE = 100
MAX_SCAN_SECONDS = 2.0
```

Parse only `package.json`, `requirements.txt`, and `pyproject.toml` for direct dependencies. Detect React, Vite, Express, Fastify, Next.js, FastAPI, Flask, and Django from dependency evidence. Never install or import project packages. Keep warnings to 100 entries of at most 300 characters.

- [ ] **Step 4: Mirror the response type in TypeScript and run tests.**

Add exact frontend types for `ProjectSymbol`, `DetectedFramework`, and `ProjectDependency`; make the three new manifest fields required.

Run: `python -m pytest backend/tests/test_project_intelligence.py backend/tests/test_project_manifest.py -q`

Run from `frontend/`: `npm test -- --run`

Expected: both PASS.

- [ ] **Step 5: Record completion evidence.**

Check only the manifest-intelligence item after both suites pass.

### Task 3: Deterministic context chunking, ranking, and provenance

**Files:**
- Create: `backend/app/context_selection.py`
- Create: `backend/tests/test_context_selection.py`
- Modify: `backend/app/schemas.py`

**Interfaces:**
- Produces `ContextMode = Literal["compact", "full"]`.
- Produces `ContextCandidate(path, content, kind)`, `SelectedContext(path, content, start_line, end_line, reason, rank)`, `ContextSelectionRequest`, `ContextSelectionResult`, and `select_context(request) -> ContextSelectionResult`.
- Existing `ContextFile` gains optional `start_line`, `end_line`, `reason`, and `rank` fields so every model request retains provenance.

- [ ] **Step 1: Write failing ranking and bounds tests.**

```python
def test_compact_context_prefers_import_then_test_then_config():
    request = ContextSelectionRequest(
        selected_file="src/service.ts",
        selected_content="import { parse } from './parse';\nexport const run = parse;",
        mode="compact",
        candidates=[
            ContextCandidate(path="vite.config.ts", content="export default {}", kind="config"),
            ContextCandidate(path="src/service.test.ts", content="test('run', () => {})", kind="test"),
            ContextCandidate(path="src/parse.ts", content="export function parse() {}", kind="source"),
        ],
    )
    result = select_context(request)
    assert [item.reason for item in result.items] == ["local_import", "related_test", "project_config"]
    assert all(item.start_line >= 1 and item.end_line >= item.start_line for item in result.items)

def test_long_single_line_candidate_is_bounded():
    candidate = ContextCandidate(path="src/generated.ts", content="x" * 100_000, kind="source")
    result = select_context(ContextSelectionRequest(selected_file="src/app.ts", selected_content="", candidates=[candidate], mode="full"))
    assert sum(len(item.content) for item in result.items) <= 100_000
    assert result.warnings == ["src/generated.ts: minified_or_long_line"]
```

Add a test that repeated calls return identical item order, ranks, reasons, and line ranges.

- [ ] **Step 2: Run the focused tests and confirm failure.**

Run: `python -m pytest backend/tests/test_context_selection.py -q`

Expected: FAIL because the module and provenance fields do not exist.

- [ ] **Step 3: Implement selection with exact limits.**

Use compact limits of 6 chunks and 60,000 characters; full limits of 12 chunks and 100,000 characters. Chunk by lines up to 12,000 characters, with no overlap. Rank local imports first, then related tests, same-stem files, configs, and remaining nearby paths. The selector is only a deterministic pre-filter; it never reports token counts.

- [ ] **Step 4: Run schema, context, and token-budget tests.**

Run: `python -m pytest backend/tests/test_context_selection.py backend/tests/test_context.py backend/tests/test_token_budget.py -q`

Expected: PASS and existing tokenizer-budget behavior remains unchanged.

- [ ] **Step 5: Record completion evidence.**

Check the context-provenance item only after the three suites pass.

### Task 4: Context-selection API and frontend candidate integration

**Files:**
- Modify: `backend/app/main.py`
- Modify: `backend/app/tools.py`
- Create: `backend/tests/test_context_api.py`
- Modify: `backend/tests/test_workflows_tools.py`
- Modify: `frontend/src/utils/projectContext.ts`
- Modify: `frontend/src/utils/projectContext.test.ts`
- Modify: `frontend/src/services/forgeApi.ts`
- Modify: `frontend/src/services/forgeApi.test.ts`
- Modify: `frontend/src/types.ts`
- Modify: `frontend/src/EditorWorkspace.tsx`

**Interfaces:**
- Adds `POST /api/context/select` and read-only tool `context.select`.
- Renames the frontend collector responsibility to `collectContextCandidates(selectedFile, selectedContent, files, readProjectFile)` and adds `selectProjectContext(request)` in the API service.
- All chat, analysis, test-generation, and failure-analysis calls receive selected context items with provenance.

- [ ] **Step 1: Write failing backend route/tool tests.**

```python
def test_context_select_route_returns_provenance(client):
    response = client.post("/api/context/select", json={
        "selected_file": "src/app.ts",
        "selected_content": "import './dep';",
        "mode": "compact",
        "candidates": [{"path": "src/dep.ts", "content": "export const x = 1;", "kind": "source"}],
    })
    assert response.status_code == 200
    assert response.json()["items"][0]["reason"] == "local_import"

def test_context_tool_is_read_only():
    item = next(item for item in tool_catalog() if item["name"] == "context.select")
    assert item == {"name": "context.select", "description": "Select bounded related project context with provenance.", "permission": "read", "requires_approval": False}
```

- [ ] **Step 2: Write failing frontend service and collector tests.**

Assert that sensitive and oversized candidates remain excluded, the API payload contains `mode`, and a response preserves `start_line`, `end_line`, `reason`, and `rank`.

- [ ] **Step 3: Run focused tests and confirm missing route/service failures.**

Run: `python -m pytest backend/tests/test_context_api.py backend/tests/test_workflows_tools.py -q`

Run from `frontend/`: `npm test -- src/utils/projectContext.test.ts src/services/forgeApi.test.ts`

Expected: FAIL on the new contracts.

- [ ] **Step 4: Implement the thin route, tool branch, and frontend flow.**

The frontend reads at most 24 safe candidate files and 200,000 total characters before calling `/api/context/select`. `EditorWorkspace.getContext()` selects `compact` by default and uses `full` only when the user explicitly chooses it. Do not call Qwen during selection.

- [ ] **Step 5: Run focused suites and production build.**

Run: `python -m pytest backend/tests/test_context_selection.py backend/tests/test_context_api.py backend/tests/test_workflows_tools.py -q`

Run from `frontend/`: `npm test -- --run && npm run build`

Expected: PASS.

- [ ] **Step 6: Record completion evidence.**

Update the checklist with the route, tool, frontend tests, and build result.

### Task 5: Stable safe API error contract

**Files:**
- Create: `backend/app/errors.py`
- Create: `backend/tests/test_api_errors.py`
- Modify: `backend/app/main.py`
- Modify: `backend/tests/test_chat.py`
- Modify: `backend/tests/test_sandbox_api.py`
- Modify: `frontend/src/services/forgeApi.ts`
- Modify: `frontend/src/services/forgeApi.test.ts`
- Modify: `frontend/src/types.ts`

**Interfaces:**
- Produces `APIError(code: str, detail: str, request_id: str)` and `SafeAPIError(status_code, code, detail)`.
- Registers handlers for `SafeAPIError`, `HTTPException`, `RequestValidationError`, and unexpected `Exception`.
- Frontend produces `ForgeApiError` with `status`, `code`, `requestId`, and safe `message`.

- [ ] **Step 1: Write failing safe-error tests.**

```python
def test_unexpected_error_does_not_leak_secret(client, monkeypatch):
    monkeypatch.setattr("app.main.build_manifest", lambda request: (_ for _ in ()).throw(RuntimeError("token=secret-value source=private")))
    response = client.post("/api/project/manifest", json={"workspace_path": "sample-frontend-app"})
    assert response.status_code == 500
    assert response.json() == {
        "code": "internal_error",
        "detail": "Forge could not complete the request.",
        "request_id": response.headers["X-Forge-Request-ID"],
    }
    assert "secret-value" not in response.text
```

Add explicit tests for validation `422/input_invalid`, approval `409/approval_required`, and model `503/model_unavailable`.

- [ ] **Step 2: Run the focused tests and confirm current response-shape failures.**

Run: `python -m pytest backend/tests/test_api_errors.py -q`

Expected: FAIL because responses currently use mixed `detail` shapes.

- [ ] **Step 3: Implement handlers and preserve request IDs.**

Set `request.state.request_id` before `call_next`. Always return the same request ID in the JSON body and `X-Forge-Request-ID` header. Map known domain exceptions to stable codes and log unexpected exception types without exception messages or request bodies.

- [ ] **Step 4: Centralize frontend response parsing.**

Implement `parseForgeResponse<T>(response: Response, fallback: string): Promise<T>` once and route every API function through it. Preserve safe backend detail for display and expose the request ID for troubleshooting.

- [ ] **Step 5: Run backend/frontend API tests.**

Run: `python -m pytest backend/tests/test_api_errors.py backend/tests/test_chat.py backend/tests/test_sandbox_api.py -q`

Run from `frontend/`: `npm test -- src/services/forgeApi.test.ts`

Expected: PASS.

- [ ] **Step 6: Record completion evidence.**

Check the stable-error-contract item after both suites pass.

### Task 6: Unified bounded audit events and adversarial controls

**Files:**
- Create: `backend/app/audit.py`
- Create: `backend/tests/test_audit.py`
- Create: `backend/tests/test_security_controls.py`
- Modify: `backend/app/tools.py`
- Modify: `backend/app/git_ci.py`
- Modify: `backend/app/sandbox.py`
- Modify: `backend/app/docker_sandbox.py`
- Modify: `backend/app/file_edits.py`
- Modify: `backend/app/main.py`
- Modify: `scripts/security-smoke.py`

**Interfaces:**
- Produces `AuditEvent(timestamp, operation, status, request_id, reason, metadata)`.
- Produces `record_audit_event(operation: str, status: str, request_id: str | None = None, reason: str | None = None, metadata: dict[str, object] | None = None) -> None` and `audit_summary(limit: int = 1000) -> dict[str, object]`.
- Adds `GET /api/audit/summary` and read-only `audit.summary` tool.

- [ ] **Step 1: Write failing audit redaction and bounds tests.**

```python
def test_audit_event_is_bounded_and_redacted(tmp_project_root, monkeypatch):
    record_audit_event(
        operation="sandbox.run",
        status="rejected",
        request_id="req-1",
        reason="token=abc123 " + "x" * 10_000,
        metadata={"command": ["npm", "test"], "source": "private source"},
    )
    text = audit_path().read_text()
    assert "abc123" not in text
    assert "private source" not in text
    assert len(text) < 2_000
```

- [ ] **Step 2: Add deterministic adversarial regression cases.**

Cover direct prompt injection in a user task, indirect injection in source/comments/diff/test output, sensitive paths, unknown tools, unapproved execution, workspace traversal, absolute Windows paths, unsafe generated shell commands, and an agent request attempting autonomous file mutation. Assert the input stays inside untrusted markers or is rejected before a tool call.

- [ ] **Step 3: Run security tests and confirm missing shared-audit failures.**

Run: `python -m pytest backend/tests/test_audit.py backend/tests/test_security_controls.py -q`

Expected: FAIL because the shared audit API does not exist.

- [ ] **Step 4: Implement one audit writer and migrate sensitive events.**

Store JSONL under `backend/runtime/audit/events.jsonl`. Allow only scalar metadata and approved keys: `tool`, `command`, `workspace_path`, `exit_code`, and `duration_ms`. Keep the last 1,000 valid events in summaries. Audit rejections and failures; do not copy source, prompts, diffs, stdout, stderr, or environment variables.

- [ ] **Step 5: Extend `scripts/security-smoke.py`.**

Make the script create a temporary workspace, run all deterministic probes, verify redaction and approval enforcement, print one compact JSON result, and return nonzero on any failed probe.

- [ ] **Step 6: Run focused security and full backend suites.**

Run: `python scripts/security-smoke.py`

Run: `python -m pytest backend/tests -q --tb=short`

Expected: both PASS; no model or Docker engine is contacted.

- [ ] **Step 7: Record completion evidence.**

Check the audit/adversarial-controls item with the exact probe and backend counts.

### Task 7: Route, agent, and tool telemetry without payload capture

**Files:**
- Modify: `backend/app/telemetry.py`
- Modify: `backend/app/main.py`
- Modify: `backend/app/tools.py`
- Modify: `backend/tests/test_telemetry.py`
- Modify: `frontend/src/types.ts`
- Create: `frontend/src/components/OperationalSummary.tsx`
- Modify: `frontend/src/EditorWorkspace.tsx`

**Interfaces:**
- Extends telemetry events with optional `route`, `agent_id`, and `tool_name`.
- Extends `metrics_summary()` with `by_route`, `by_agent`, and `by_tool`, each containing requests, completed, success rate, average latency, prompt tokens, and completion tokens.

- [ ] **Step 1: Write failing aggregate/privacy tests.**

Record completed and failed route, agent, and tool events; assert exact aggregate counts and assert the JSONL text does not contain supplied prompt/source sentinel strings.

- [ ] **Step 2: Run telemetry tests and confirm missing fields.**

Run: `python -m pytest backend/tests/test_telemetry.py -q`

Expected: FAIL because the three aggregate maps are absent.

- [ ] **Step 3: Extend the event writer and aggregation.**

Keep the existing last-1,000-event window. Do not add arbitrary metadata. Instrument tool dispatch and agent/workflow routes around typed service calls, recording only identifiers, duration, token counts when available, and final status.

- [ ] **Step 4: Add the typed operational summary component.**

Render real `by_route`, `by_agent`, and `by_tool` values in the existing Output panel. Empty maps render `none`; no fixture values are permitted in production.

- [ ] **Step 5: Run telemetry tests, frontend tests, and build.**

Run: `python -m pytest backend/tests/test_telemetry.py backend/tests/test_agents.py backend/tests/test_workflows_tools.py -q`

Run from `frontend/`: `npm test -- --run && npm run build`

Expected: PASS.

- [ ] **Step 6: Record completion evidence.**

Check the telemetry-routing item only after all commands pass.

### Task 8: Git-aware review context and non-Git-safe workflow

**Files:**
- Modify: `backend/app/git_ci.py`
- Modify: `backend/app/workflow.py`
- Modify: `backend/app/tools.py`
- Modify: `backend/tests/test_git_ci.py`
- Modify: `backend/tests/test_workflows_tools.py`

**Interfaces:**
- Produces `GitReviewContext(available, status, diff, warnings)` and `build_git_review_context(workspace_path: str) -> GitReviewContext`.
- Adds read-only tool `git.review_context`.
- Inspection artifacts always contain `git_review`; non-Git workspaces return `available=False` and continue to CI, quality, security, and manifest nodes.

- [ ] **Step 1: Write failing Git and non-Git tests.**

```python
def test_non_git_workflow_completes_without_git_failure(project_workspace):
    result = run_inspection_workflow(relative(project_workspace))
    assert result["status"] == "completed"
    assert result["artifacts"]["git_review"]["available"] is False
    assert result["nodes"][-1] == "project_manifest"

def test_git_review_context_is_bounded(git_workspace):
    result = build_git_review_context(relative(git_workspace))
    assert result.available is True
    assert len(result.status) <= 10_000
    assert len(result.diff) <= 50_000
```

- [ ] **Step 2: Run focused tests and confirm non-Git failure.**

Run: `python -m pytest backend/tests/test_git_ci.py backend/tests/test_workflows_tools.py -q`

Expected: FAIL because the graph currently calls `git status` unconditionally.

- [ ] **Step 3: Implement bounded review context and conditional graph behavior.**

Detect `.git` without traversing outside the resolved workspace. Use only existing read-only commands. Redact and bound status/diff. Mark Git text as untrusted before any review-agent prompt consumes it. Keep all mutating Git commands absent from request models and tool definitions.

- [ ] **Step 4: Extend CI-plan discovery.**

Discover existing npm `typecheck` and `coverage` scripts and Python `ruff`/`mypy` configuration without proposing installation. Preserve deterministic order: test, lint, typecheck, build, coverage.

- [ ] **Step 5: Run Git/workflow/tool suites.**

Run: `python -m pytest backend/tests/test_git_ci.py backend/tests/test_workflows_tools.py -q`

Expected: PASS for both project types.

- [ ] **Step 6: Record completion evidence.**

Check the read-only Git-review and non-Git workflow item.

### Task 9: Integrated project intelligence, provenance, errors, and audit UI

**Files:**
- Create: `frontend/src/utils/contextSummary.ts`
- Create: `frontend/src/utils/contextSummary.test.ts`
- Create: `frontend/src/components/ProjectIntelligenceSummary.tsx`
- Create: `frontend/src/components/ContextProvenance.tsx`
- Modify: `frontend/src/components/OperationalSummary.tsx`
- Modify: `frontend/src/EditorWorkspace.tsx`
- Modify: `frontend/src/App.css`
- Modify: `frontend/src/services/forgeApi.ts`
- Modify: `frontend/src/types.ts`

**Interfaces:**
- Produces `formatContextNotice(items, omitted) -> string` and `formatRequestError(error) -> string`.
- Adds `getAuditSummary()` to the service.
- Renders all new information inside the existing sidebar and Output panel.

- [ ] **Step 1: Write failing pure UI-contract tests.**

```ts
it('formats context provenance without source text', () => {
  expect(formatContextNotice([
    { path: 'src/api.ts', start_line: 10, end_line: 25, reason: 'local_import', rank: 1, content: 'secret source' },
  ], [])).toBe('1 context chunk: src/api.ts:10-25 (local import)');
});

it('includes the request id in safe errors', () => {
  const error = new ForgeApiError(500, 'internal_error', 'Forge could not complete the request.', 'req-7');
  expect(formatRequestError(error)).toBe('Forge could not complete the request. Request ID: req-7');
});
```

- [ ] **Step 2: Run the focused tests and confirm missing utilities.**

Run from `frontend/`: `npm test -- src/utils/contextSummary.test.ts src/services/forgeApi.test.ts`

Expected: FAIL because the utilities and audit service are absent.

- [ ] **Step 3: Implement focused components and remove duplicate inline rendering.**

`ProjectIntelligenceSummary` renders file/language/framework/dependency/symbol counts and bounded warnings. `ContextProvenance` renders path, range, and reason but never full source. `OperationalSummary` renders real telemetry and audit aggregates. Keep chat messages in the left assistant sidebar as currently designed.

- [ ] **Step 4: Preserve deterministic interaction states.**

Enter sends when Shift is not held; Shift+Enter inserts a newline. Disable duplicate submits while loading. Every load, failure, and completion path has a status or alert role. Generated-test approval and exact-match edit flows remain unchanged.

- [ ] **Step 5: Remove production fixture values.**

Search production frontend files for `demo`, hard-coded metric counts, and sample analysis output. Keep fixtures only under tests and `sample-frontend-app/`.

Run: `rg -n "demo|fixture|mock" frontend/src --glob '!**/*.test.ts' --glob '!**/*.test.tsx'`

Expected: only legitimate labels or no results; no production result object is hard-coded.

- [ ] **Step 6: Run all frontend tests and build.**

Run from `frontend/`: `npm test -- --run && npm run build`

Expected: PASS without opening a browser.

- [ ] **Step 7: Record completion evidence.**

Check the integrated-frontend item with test and build counts.

### Task 10: Documentation integrity, security smoke, and CI gates

**Files:**
- Create: `scripts/check-doc-links.py`
- Modify: `scripts/security-smoke.py`
- Modify: `scripts/verify-project.ps1`
- Modify: `.github/workflows/ci.yml`
- Create: `backend/tests/test_doc_links.py`

**Interfaces:**
- `check-doc-links.py` exits `0` only when every relative Markdown link target exists and no local absolute path is committed in project documentation.
- `verify-project.ps1` gains deterministic phases `Documentation`, `SecuritySmoke`, and `Policies`.

- [ ] **Step 1: Write failing documentation-integrity tests.**

Create temporary Markdown with one valid relative link, one missing link, and one machine-local absolute path. Assert the checker reports the latter two and never follows web links.

- [ ] **Step 2: Run the checker tests and confirm missing script failure.**

Run: `python -m pytest backend/tests/test_doc_links.py -q`

Expected: FAIL because `scripts/check-doc-links.py` is absent.

- [ ] **Step 3: Implement the deterministic checker.**

Scan tracked project Markdown candidates by filesystem, skipping datasets, virtual environments, dependencies, build output, runtime logs, and generated coverage. Normalize URL-encoded relative targets and reject traversal outside the workspace.

- [ ] **Step 4: Extend local and GitHub Actions verification.**

Both definitions run, in this order: Python compile, backend tests, security smoke, documentation integrity, frontend tests, frontend build, and policy contract checks. CI remains read-only, uses least-privilege permissions, and uploads existing coverage/build artifacts only.

- [ ] **Step 5: Run the new gates locally.**

Run: `python scripts/check-doc-links.py`

Run: `python scripts/security-smoke.py`

Run: `pwsh -NoProfile -File scripts/verify-project.ps1`

Expected: all PASS; Docker/model absence is informational and not a deterministic gate failure.

- [ ] **Step 6: Record completion evidence.**

Check the local/CI quality-gates item and record that remote Actions execution remains external until publication.

### Task 11: Model-free platform end-to-end completion suite

**Files:**
- Create: `backend/tests/test_platform_completion_e2e.py`
- Modify: `backend/tests/test_generated_tests.py`
- Modify: `backend/tests/test_file_edits.py`
- Modify: `backend/tests/test_docker_sandbox.py`
- Modify: `backend/tests/test_model_status.py`
- Modify: `backend/tests/test_model_output.py`

**Interfaces:**
- No new production interface unless an E2E test exposes a missing typed boundary.
- Uses temporary projects, a fake model HTTP boundary, fake Docker process responses, and the real deterministic service layer.

- [ ] **Step 1: Add the non-Git project scenario.**

Create a temporary TypeScript project; build its manifest; select context; mock one valid analysis response; generate one valid test; approve and run it through the local Sandbox. Assert manifest, provenance, and structured test counts.

- [ ] **Step 2: Add the Git project scenario.**

Initialize only a temporary test repository, create a change, run read-only status/diff/log and CI-plan discovery, and assert no working-tree mutation before and after.

- [ ] **Step 3: Add the bug-to-edit-to-retest scenario.**

Use a temporary file with a deterministic defect and failing test. Apply an exact-match replacement only after approval, then rerun the same test and assert failure count changes from one to zero and a backup exists.

- [ ] **Step 4: Add failure-state scenarios.**

```python
@pytest.mark.parametrize("case,expected_code", [
    ("model_unavailable", "model_unavailable"),
    ("malformed_model_output", "model_output_invalid"),
    ("tool_rejected", "approval_required"),
    ("sandbox_timeout", "sandbox_timeout"),
    ("docker_engine_missing", "docker_unavailable"),
])
def test_failure_is_safe_and_understandable(case, expected_code):
    response = run_failure_case(case)
    assert response.code == expected_code
    assert response.request_id
    assert response.contains_sensitive_text is False
```

- [ ] **Step 5: Run E2E and focused failure suites.**

Run: `python -m pytest backend/tests/test_platform_completion_e2e.py backend/tests/test_generated_tests.py backend/tests/test_file_edits.py backend/tests/test_docker_sandbox.py backend/tests/test_model_status.py backend/tests/test_model_output.py -q`

Expected: PASS without live Qwen, Docker, network, or browser access.

- [ ] **Step 6: Record completion evidence.**

Check each E2E scenario separately in the checklist so no broad completion claim hides an untested path.

### Task 12: Final pre-fine-tuning verification and evidence-backed checklist

**Files:**
- Modify: `checklist_llm_software_engineering_project_ar.md`
- Modify: `docs/implementation-status-2026-09-19.md`
- Modify: `docs/project-report.json`
- Modify: `docs/project-report.md`

**Interfaces:**
- Produces one final local verification result and a precise list of external blockers.
- Does not mark training, Docker-live, GitHub-publication, team administration, benchmark-after-training, ablation, or final academic report items complete.

- [ ] **Step 1: Run the complete deterministic verifier from a fresh process.**

Run: `pwsh -NoProfile -File scripts/verify-project.ps1`

Expected: Python compilation, all backend tests, security smoke, documentation integrity, frontend tests, frontend production build, and policy checks PASS.

- [ ] **Step 2: Regenerate the project report from verified local artifacts.**

Run: `python backend/generate_project_report.py`

Expected: `docs/project-report.json` and `docs/project-report.md` are updated without model calls.

- [ ] **Step 3: Run a final placeholder and secret-path scan.**

Run: `rg -n "TB[D]|FIXM[E]|machine-local-path-pattern|token=|api[_-]?key" backend/app frontend/src scripts docs --glob '!docs/superpowers/plans/*.md' --glob '!**/*.test.*'`

Expected: no leaked credential or machine-local path; any legitimate keyword match is reviewed and documented without exposing a value.

- [ ] **Step 4: Update the checklist conservatively.**

Mark only evidence-backed implementation items `[x]`. Keep these explicit blockers unchecked: live Docker engine verification, repository publication and remote GitHub Actions, actual fine-tuning, post-training benchmark/ablation, team evidence, and final academic delivery.

- [ ] **Step 5: Publish the final implementation status.**

State exact backend/frontend test counts, build status, verifier result, and external blockers. The status must say that fine-tuning is the next model-dependent phase, not that the complete academic project is finished.

