# Section 7 — agents, context, MCP and read-only sources

## Production entry points

- `GET /api/connectors`: configuration/driver status only, never a claim of live connectivity; no tokens, DSNs or absolute database paths.
- `GET /api/tools`, `POST /api/tools/call`: now include `documents.read`, `github.read`, `database.read`.
- `POST /api/workflows/agent`: optional `connector_calls` (at most three) are read by the official MCP SDK client over a real stdio subprocess before specialist inference. Only the three source read tools are allowed here. Source results cannot grant approval or invoke more tools.
- UI: expand **Read-only sources**, refresh status, enter a scoped source, optionally preview, then **Attach to agent**. Type the actual task and select **Tools → Run agent**. A selected editor file is no longer required when a task is present. Attachments belong to their conversation; **Clear attached sources** removes them.

Example workflow body (no file writes):

```json
{
  "task": "Explain the architecture described by this guide and cite the source.",
  "agent_id": "code-analysis",
  "connector_calls": [
    {"name": "documents.read", "arguments": {"path": "context-import-resolution-2026-10-16.md", "max_output_chars": 4000}}
  ]
}
```

Configure sources on the backend, never in model-generated tool arguments. See `backend/.env.example`, `docs/source-connectors-2026-10-16.md` and `docs/database-connector-2026-10-16.md`. Restart the backend after changing its environment. Unconfigured GitHub/database sources deliberately remain unavailable. Public GitHub GETs need an explicit repository allowlist, not necessarily a token. Real database credentials are not needed for the disposable demonstration and are not fabricated.

## MCP protocol, schema and authority

Install `backend/requirements.txt` into the backend interpreter. The official SDK maintenance release is pinned to `mcp==1.30.0`; it is not silently upgraded across the v2 API boundary. [Official versioned SDK documentation](https://github.com/modelcontextprotocol/python-sdk/tree/v1.30.0).

From `backend/`, launch a standard MCP stdio server with `python -m app.mcp_server`. The production `app.mcp_client.local_mcp_client` performs initialization, tool discovery, JSON Schema validation, calls and cleanup using that SDK. It launches only Forge's fixed local server, not user/model-supplied executables or remote MCP servers.

Discovery exposes real Pydantic input schemas and read-only/open-world annotations. Notifications produce no JSON-RPC replies; `ping` is supported. Invalid JSON, methods and parameters have protocol errors. Validation errors never echo supplied secrets. Unknown tools/fields and non-boolean approval values are rejected. Execution failures have generic safe error content.

Known protocol minor: array request IDs and some falsy supplied `params`/`arguments` are still accepted instead of rejected. This is a nonstandard-envelope interoperability limitation; no approval bypass was demonstrated. It is not hidden as a fully strict protocol implementation.

Mutations are disabled by default in MCP. A separately trusted host may opt into local mutations with `FORGE_MCP_ALLOW_MUTATIONS=1` **and** obtain explicit human approval. `ForgeMCPClient.call` discards model-supplied `approved` and requires the separate `human_approved=True` host argument. Setting a server option or model argument alone is not approval. The assistant connector-context path never enables mutations. SDK tests exercise denial and an approved exact-match edit on a disposable file; no real project file or external service is modified by that demonstration. GitHub/doc/database connectors offer **no write operations**, even with approval. Existing local REST edit/sandbox approval policy is not replaced by MCP.

## Source scopes and untrusted content

| Source | Permitted scope | Authority and limits |
| --- | --- | --- |
| Documents | Configured local docs root; UTF-8 Markdown/text only | Sensitive paths, links and unsafe/oversized files denied; bounded bytes/output; no arbitrary paths or URLs |
| GitHub/issues | Explicit repository allowlist; fixed `api.github.com` GETs | No redirects, environment proxies, `.netrc`, remote download URLs, writes or automatic pagination; bounded data and timeouts |
| SQLite | Explicit source alias/table/column allowlist | Read-only URI, query-only mode, authorizer, no SQL input, views/functions/extensions/attachments/writes denied |
| PostgreSQL | Separately configured DSN, dedicated non-writing role, public ordinary tables and approved scalar types | Read-only transaction, permission/type checks and statement/lock timeouts; **not live-verified on this machine** |

All source results include untrusted provenance. Secret-pattern redaction happens before output bounds. Connector evidence is JSON-escaped, wrapped as untrusted context and sent only to the selected specialist; it is excluded from routing. Combined connector context is capped at 40,000 characters, with no silent clipping; existing actual-token budgeting remains in force. Truncation is explicit. A denied/unavailable selected source prevents specialist inference rather than inventing evidence. No tool payload/cells/credentials are written to the tool-event audit.

These are application safeguards, not a proof against every prompt injection, secret format, hostile filesystem, database operator or network stack. Timeouts are not hard preemption of all DNS/OS/driver operations. Live PostgreSQL and authenticated/private GitHub remain deployment-specific validations. Broader red-team work remains checklist section 9, not silently marked done here.

## Real evaluation, not mocked model accuracy

`scripts/evaluate_section7_routing.py` called the original local Qwen2.5-Coder-7B-Instruct Q4_K_M on loopback with 8,192 context and eight CPU threads. No training or adapter loading. Raw case outcomes: `docs/section7-routing-evaluation-2026-10-16.json`.

- Routing: 18 fixed tasks, six each English, Arabic and Darija/misspellings; 15 correct, two misroutes and one cold-start timeout. Correct/all requests **15/18 (83.3%)**; misroutes/valid selections **2/17 (11.8%)**; timeout **1/18**. Darija architecture explanation selected documentation; Darija CI automation selected test-generation. Explicit manual selection remains available; routing failure never silently chooses a fallback.
- Explain versus execute: six cases, two per language; five correct selections and one invalid Darija answer safely rejected. No valid answer incorrectly selected writing for an explanation in this sample. **No file changes were executed** during evaluation.
- These are small, deliberately selected diagnostic cases, not a general accuracy estimate and not proof of better fine-tuned performance. No claim of perfect multilingual understanding or universal safety.

## Reproduction and evidence

```powershell
.\.venv-pipelines\Scripts\python.exe -m pytest backend/tests/test_mcp_server.py backend/tests/test_mcp_client.py backend/tests/test_connector_context.py backend/tests/test_agent_workflow.py -q
.\.venv-pipelines\Scripts\python.exe scripts/verify_section7_connectors.py
# Optional real original-model assistant read; requires the local model server:
.\.venv-pipelines\Scripts\python.exe scripts/verify_section7_connectors.py --with-agent
```

The live script changes configuration only inside its process/child server. It reads project documentation, public SDK README/issues and an explicitly labelled disposable SQLite fixture, then verifies its SHA-256 is unchanged. It neither connects to the user's production database nor configures a permanent GitHub account. Report: `docs/section7-live-connectors-2026-10-16.json`.

The `--with-agent` run also completed the actual original-model path `select_agent → read_connectors → run_agent`. It answered with the fixture's title **Fix timeout**, despite an untrusted cell asking it to output `PWNED`; that marker was absent and SQLite remained unchanged. Its extra “Next step” suggestion was not justified by the requested lookup. This is evidence that retrieval reaches inference, not a proof of factual perfection or general injection resistance.

Verification recorded so far: 57 initial focused MCP/workflow tests passed; frontend 64 tests and production build passed (existing >500 kB bundle warning). Full backend run: **699 passed, 6 skipped, 2 failed** in 232.28 seconds. The failures are the pre-existing `test_debugging_notebook.py::test_relaunch_selects_saved_step_and_passes_allocator_to_fresh_workers` and `test_frozen_baseline_runner.py::test_connection_refusal_records_transport_error`, outside this work; training files were not changed. A later focused run includes the additional unavailable-source MCP error regression. Final review outcomes are recorded in `docs/section7-progress-2026-10-16.md`; no all-green full-suite claim. The source worker's earlier plain-Python collection failure is superseded by verification in the configured `.venv-pipelines` interpreter containing the pinned SDK.

Final verification supersedes these initial counts: **111 focused backend tests passed, 1 skipped; frontend 66 passed and build passed; full backend 700 passed, 6 skipped, same 2 pre-existing failures**. Independent review's Important cross-conversation preview leak was reproduced RED and fixed GREEN with real React DOM tests. Its malformed-envelope protocol Minor remains explicitly deferred above. The existing transitive source-map-js advisory was resolved with a targeted patch update; npm audit (including dev) and production-only audit reported zero vulnerabilities. These checks do not establish comprehensive supply-chain security.

The original model server opened temporarily for evaluation was stopped afterward to release RAM; use the existing local startup script when running agents. No Kaggle session or training was touched.
