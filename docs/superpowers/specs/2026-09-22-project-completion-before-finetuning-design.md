# Forge Completion Before Fine-tuning — Design

## Objective

Complete the programmable local platform before fine-tuning. The platform must
open local projects, understand their structure, build bounded and traceable
context, run the existing specialist-agent and tool workflows, execute approved
checks safely, expose operational evidence, and pass repeatable end-to-end
verification. Fine-tuning, post-training evaluation, quantization comparison,
and ablation remain the final phase.

## Verified baseline

At the start of this design:

- The backend suite passes with 175 tests.
- The frontend suite passes with 30 tests.
- The frontend production build succeeds.
- FastAPI, the React workspace, local Qwen access, six agents, MCP-style tools,
  generated-test execution, exact-match edits, Git inspection, CI discovery,
  security scanning, telemetry, and project reports already exist.
- Docker sandbox support is implemented but cannot be claimed operational until
  the Docker Desktop Linux engine and the configured images are available.
- This directory is not a Git repository, so remote publication and real
  GitHub Actions execution are external delivery steps.

## Scope

The remaining implementation is organized as vertical slices. Each slice must
include backend behavior, API contracts, frontend consumption when applicable,
focused tests written first, complete affected test suites, and a checklist
update backed by command output.

### Slice 1 — Project intelligence and context provenance

Extend the project manifest from a file inventory into bounded structural
intelligence:

- Detect supported frameworks and direct dependencies from supported local
  config formats, treating their contents as untrusted data and never installing
  packages.
- Extract imports, functions, classes, and HTTP endpoints for Python and
  JavaScript/TypeScript.
- Preserve file paths and one-based line numbers for every extracted symbol.
- Limit files, bytes, symbols per file, and parse time; malformed files produce
  bounded warnings instead of failing the manifest.
- Never read excluded, generated, dependency, binary, symlinked, oversized, or
  sensitive files.

Improve related-context selection:

- Split long text files into bounded chunks rather than silently sending whole
  files or dropping all useful content.
- Rank selected-file imports, related tests, configuration, and nearby symbols
  deterministically.
- Attach a reason and source range to each selected context item.
- Keep the llama-server tokenizer as the final token-budget authority. Context
  selection may reduce candidates but must never claim token accuracy from
  character counts.
- Expose compact and full bounded modes for later comparison.

The frontend will display a concise architecture/context summary. It will not
render a new dashboard or duplicate the existing explorer.

### Slice 2 — Reliability, security, and audit completeness

- Normalize API errors into a stable response contract carrying a request ID,
  safe error code, and user-facing detail without prompts, source content, or
  secrets.
- Add deterministic adversarial tests for direct and indirect prompt injection,
  secret leakage, unsafe tool requests, approval bypass, workspace escape,
  excessive agent autonomy, and unsafe generated output patterns.
- Record rejected and failed sensitive operations in bounded audit events.
- Keep all source, comments, diffs, test output, and external text explicitly
  untrusted at model boundaries.
- Preserve exact human approval for Sandbox execution and file edits.

No test may claim that prompt injection is completely solved. The evidence is a
documented set of controls and reproducible probes.

### Slice 3 — Git, CI, and operational telemetry

- Feed read-only Git status/diff context into review workflows when `.git`
  exists while preserving full functionality for projects without Git.
- Keep push, reset, checkout, remote mutation, package installation, and deploy
  execution disabled.
- Add deterministic code-quality, security-smoke, and documentation-integrity
  checks to local verification and the GitHub Actions definition.
- Extend telemetry with bounded agent-route, tool-result, latency, token, and
  success/failure aggregates. Prompts and source code remain excluded.
- Surface the same real metrics through the existing frontend output area.

Remote GitHub publication and a remote workflow run require a repository and
credentials; local code readiness must not be represented as remote success.

### Slice 4 — Integrated frontend workflows

- Display project structure, context provenance, stable errors, audit summaries,
  and real operational metrics using the existing VS Code-like layout.
- Preserve the current generated-test flow: generate, approve, run, explain,
  exact-match edit, and re-run the same test.
- Remove remaining production paths that depend on demo-only data. Development
  fixtures may remain isolated in tests or the sample project.
- Keep Enter-to-send, loading, failure, and completion states accessible and
  deterministic.

### Slice 5 — End-to-end completion gate

Provide automated coverage for:

1. A local project without Git from manifest through analysis and approved test
   execution.
2. A Git project through read-only status/diff/log and CI-plan discovery.
3. Bug detection through suggested exact edit, human approval, and test re-run.
4. Model unavailable, malformed model output, tool rejection, Sandbox timeout,
   and missing Docker engine with understandable responses.
5. Security-smoke and audit-log behavior without browser or model calls.

The final local verifier must compile Python, run all backend and frontend tests,
build the frontend, validate tool policies, and report external blockers
separately. Browser automation remains excluded unless explicitly requested.

## Architecture and boundaries

- `project_manifest.py` owns deterministic workspace inventory and structural
  extraction.
- A dedicated backend context-selection module owns chunking, ranking, reasons,
  and source ranges. It must not call the model.
- `token_budget.py` remains the only final pre-inference capacity gate.
- HTTP routes stay thin and translate domain failures into the shared safe error
  contract.
- Agent and MCP orchestration consume typed services; they do not bypass path,
  approval, or Sandbox policies.
- Frontend services mirror backend types and UI components only render verified
  response fields.

## Error handling

- Invalid user input returns 422 with a stable safe code.
- Missing approval returns 409 and creates an audit event where the operation is
  sensitive.
- Missing model service returns 503 with startup guidance.
- External tool and Docker readiness failures fail closed.
- Unexpected failures receive a request ID but never include stack traces,
  prompts, source code, environment variables, or credentials in API responses.

## Testing strategy

- Use test-driven development for every behavior change: focused failing test,
  minimal implementation, focused passing test, then the complete affected
  suites.
- Prefer real parsers and temporary workspaces over mocks. Mock only the model,
  external process, Docker, or network boundary.
- Run backend and frontend suites plus the production build at each completed
  vertical slice.
- Do not call the model, launch training, download datasets, open a browser, or
  require Docker during deterministic verification.

## Completion criteria before fine-tuning

The pre-training platform is complete only when:

- All five slices above are implemented and verified.
- No production feature presents fixture/demo values as real results.
- The checklist is updated only for evidence-backed items.
- Local verification passes from a clean process without model or browser calls.
- Docker, GitHub publication, credentials, and other unavailable external state
  are reported as explicit delivery blockers rather than marked complete.
- The only remaining model-dependent engineering work is fine-tuning and the
  evaluations that require its exported model. Final academic reporting,
  team-administration evidence, and external publication remain delivery work
  controlled by the user and the eventual training results.

## Non-goals for this phase

- Training or modifying model weights.
- Downloading or cleaning additional training datasets.
- Publishing to GitHub or performing remote mutations.
- Automatically installing dependencies or deploying applications.
- Claiming live Docker isolation while the Linux engine is unavailable.
- Replacing the existing interface with a new visual design.
