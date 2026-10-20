# Sandbox, Git/CI, MCP/LangGraph Design

## Scope

Add the remaining platform foundations without waiting for fine-tuning. The
fine-tuned model will later replace the current local Qwen inference provider;
these subsystems must remain model-independent.

## Decisions

1. Start with a local Sandbox MVP because tests and generated patches need an
   execution boundary before Git/CI orchestration can be trusted.
2. The first runner uses `subprocess` with `shell=False`, an executable
   allowlist (`pytest`, `npm test`, and `npm run test`), project-root path
   containment, a timeout, output limits, a scrubbed environment, process-tree
   cleanup, and JSONL audit records.
3. This MVP explicitly does not claim network or kernel isolation. The runner
   interface will allow a Docker/WSL implementation later without changing the
   API contract.
4. Git integration starts read-only (`status`, `diff`, `log`) and CI execution
   goes through the Sandbox policy. Push, reset, checkout, and arbitrary hooks
   remain disabled by default.
5. MCP/LangGraph is added behind typed tool and approval interfaces. Tools are
   allowlisted, source text is untrusted data, and sensitive operations require
   explicit human approval.
6. Every execution returns a structured result and appends an audit record.

## API contract

- `GET /api/sandbox/policy`: exposes the active local policy.
- `POST /api/sandbox/run`: accepts a relative workspace and an allowlisted
  command; returns status, exit code, bounded stdout/stderr, duration, and run
  id.

## Verification gates

- Unit tests cover shell injection rejection, command rejection, path escape,
  successful allowlisted execution, timeout, output bounding, and audit output.
- API contract tests cover policy and run responses.
- Existing backend and frontend suites remain green.
- Checklist entries are checked only after command output proves each gate.

## Follow-up phases

1. Finish Sandbox timeout/output/API coverage.
2. Add read-only Git service and CI plan service.
3. Add typed MCP tool registry and LangGraph-style orchestration state.
4. Add end-to-end local-project and Git-project verification without opening a
   browser.
5. Add final report and update the reproducible benchmark documentation.
