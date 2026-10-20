# Forge implementation checkpoint — 2026-09-19

This is a verified implementation checkpoint, not the final research report.

## Pre-fine-tuning data gate — 2026-09-23

- Added `training/prepare_training_archives.py`, a streaming preparation gate
  for the eight final agent archives. It preserves split boundaries, computes
  missing Qwen token counts when a local tokenizer is supplied, rejects rows
  above the configured budget, refuses to overwrite outputs, and writes an
  atomic ZIP.
- Added regression coverage for filtering, split preservation, metadata
  preservation, and invalid split handling.
- Verified after the change: backend `206 passed`, frontend `31 passed`,
  frontend production build succeeded, and documentation integrity passed for
  31 Markdown files.
- The large final archives are intentionally not duplicated on this Windows
  workspace because only about 19.6 GiB is free. The gate is ready to run in
  Kaggle/Colab before each agent's training job.
- Added `training/validate_training_gate.py`, which fails closed until all
  archives exist, token counts are within budget, and license evidence is
  explicitly approved. The current candidate manifest correctly fails this
  gate because its license status is still `review_required` and several
  archives contain over-budget records.

## Git review integration — 2026-09-23

- Added read-only `POST /api/git/review`. It reads the bounded Git status and
  diff, routes the diff to the `code-review` agent as untrusted data, and
  returns explicit `no_changes` and `git_unavailable` states without calling
  the model.
- Focused Git/CI tests pass (`7 passed`); the complete backend suite passes
  (`208 passed`). Documentation integrity and release-readiness checks also
  pass.
- Added the frontend `Review Git diff` control and bounded Output summary;
  frontend tests pass (`32 passed`) and the production build succeeds.

- Added a reproducible single-agent versus multi-agent benchmark mode to
  `backend/benchmark_real.py`; it records the selected team and does not edit
  source files or training data.
- Parameterized `scripts/start-forge.ps1` with model path, context size, and
  thread count so a converted fine-tuned GGUF can be selected safely after
  Colab training; WhatIf coverage verifies propagation without starting any
  service.
- Added read-only artifact inspection at `python -m app.model_artifact`; it
  distinguishes GGUF, HF checkpoints, and LoRA adapters and refuses to claim
  runtime readiness for non-GGUF exports.
- Added `scripts/run-agent-ablation.ps1` to run single-agent and multi-agent
  benchmark reports and produce their comparison; `-WhatIf` previews all
  commands without calling the model.
- Synchronized the Arabic project checklist with verified implementation
  evidence for MCP policy, Sandbox execution, generated-test kinds, CI result
  display, and deployment planning; external GitHub publication, Docker
  isolation, and post-training metrics remain explicitly open.
- Added `scripts/security-smoke.py` and included it in the project verifier;
  eleven deterministic checks pass without model calls or browser access,
  including direct/indirect prompt-injection containment and approval gates.
- Added `scripts/check-doc-links.py`; documentation integrity passes for 30
  Markdown files and is enforced by the verifier and CI.
- Updated the independent pipeline verifier to validate the existing real-data
  pilot bundle (`4,031` rows, `264` repositories, split separation, license
  evidence, and ZIP integrity); pipeline tests pass (`27 passed`).
- The frontend Project Report summary now displays the Security Smoke status
  and number of checks from the read-only report artifact.
- Added `scripts/check-model-export.ps1` as a fail-closed handoff command for
  Colab exports; it refuses non-GGUF checkpoints and adapters before startup.
- Added `docs/post-training-handoff.md` with the reproducible export,
  verification, startup, and single-vs-team evaluation sequence.

## Verified now

- Backend test suite: `212 passed` after the project-intelligence, security,
  documentation-integrity, and end-to-end workflow checks were added.
- Backend coverage: `87%` total; JSON report at
  `benchmarks/results/backend-coverage.json`.
- Python compilation: all files under `backend/app` compile successfully.
- Frontend tests: `32 passed`.
- Frontend coverage: `85.71%` statements, `65.3%` branches, `96.29%`
  functions, and `90.43%` lines. The HTML/JSON report is under `frontend/coverage/`.
- Frontend production build: successful.
- Live API health: `{"status":"ok"}`.
- Live Sandbox execution: `npm test` in `frontend` returned `completed`,
  exit code `0`, 20 passing tests, bounded stdout, and an audit run id.
- Local-project integration: `sample-frontend-app` (without Git) produced a
  read-only CI plan with `npm test` and `npm run build`; Sandbox execution of
  both `npm test` and `npm run build` returned `completed`, exit code `0`; the
  test run reported 5 passing tests.
- Generated-test validation: a temporary generated Vitest test ran through
  `/api/tests/validate` with approval and coverage; it returned one passing
  test, `93.93%` statements, `96.29%` lines, and left no temporary file.
- End-to-end project checks: a temporary local project produced a CI plan and
  ran a real pytest command through the Sandbox; a temporary Git project was
  initialized and inspected through read-only status/log/workflow endpoints;
  a bug → approved exact-match fix → retest flow passed with a backup artifact.
- MCP security checks: the stdio bridge rejected an unapproved Sandbox call
  and completed a read-only CI-plan call; the MCP test file now has four
  passing checks.
- Security smoke now also covers jailbreak-text containment, secret redaction,
  sensitive-path rejection, and read-only supply-chain heuristics for package
  lifecycle hooks and remote/unpinned dependency sources; the deterministic
  smoke run passed 13/13 checks without model or browser calls.
- Unified verification: `scripts/verify-project.ps1` passed compilation,
  backend tests, frontend tests/build, API health, six-agent discovery, the
  three-tool allowlist, and the Sandbox shell policy; no browser was opened.
- With `-SkipApi -TrainingData`, the same verifier passed the starter JSONL
  check and the real-data verifier: 4,031 rows across 264 repositories with
  3,378/352/301 train/validation/test rows and ZIP integrity.
- Sandbox results now include structured common runner counts (`passed`,
  `failed`, `skipped`, `xfailed`, and `xpassed`) and generated-test UI displays
  those counts when available.
- Sandbox results also expose bounded, redacted failure identifiers from common
  pytest/Vitest output, and generated-test validation displays them.
- The read-only inspection workflow now runs `security_audit` between quality
  scanning and the project manifest, exposing sensitive filenames and quality
  findings in the same inspection result and UI output.
- Added `/api/tests/analyze-failure`: it sends bounded test output and optional
  file context to Qwen and returns structured causes, next steps, and confidence;
  it never applies edits or executes a repair automatically.
- Added `/api/files/edit` and MCP `file.edit` for explicit exact-match edits;
  ambiguous edits are rejected, approved edits are atomic, backed up, and audited.
- Added the UI flow for entering an expected/replacement pair and applying it
  only after an explicit confirmation from the user.
- The inspection Output panel now lists every discovered CI check and lets the
  user select which approved check to run instead of always running the first.
- Added bounded `/api/agents/team` orchestration for two or three selected agents;
  each later agent receives earlier results as explicitly untrusted context, and
  the UI exposes a coordinated review button.
- Added an optional Docker Sandbox adapter and explicit policy/readiness
  endpoints. It fails closed when the Docker client, engine, or configured
  image is unavailable; the current host reports `docker_engine_unavailable`.
- Added Python/Node Docker image definitions and a guarded
  `scripts/build-sandbox-images.ps1`; `-WhatIf` validation passed without
  attempting a build.
- Docker readiness now handles missing client, unavailable engine, probe
  timeout, and image-probe errors without returning an unhandled server error.
- Added conservative secret redaction for common token formats, private-key
  blocks, Git output, Sandbox output, and completed model responses; focused
  security tests pass.
- Integration verification confirmed a token printed by a Sandbox test is
  returned only as `[REDACTED]`.
- The direct `/api/sandbox/run` endpoint now requires an explicit
  `approved: true` flag, matching the MCP/tool approval gate; unapproved
  requests return HTTP 409, are recorded as rejected audit events, and the
  approved path was tested locally.
- The Docker runner now applies the same direct approval guard and redacts
  Docker stdout/stderr before returning or auditing results; Docker remains
  fail-closed when the engine is unavailable.
- Docker Sandbox runs now receive unique container names and force-remove the
  named container after a timeout. Focused Docker tests passed (`12 passed`),
  followed by the complete backend suite (`175 passed`).
- Added a bounded read-only `/api/project/manifest` endpoint and frontend
  control. It inventories supported files, languages, config files, and test
  files while excluding sensitive names and generated/dependency directories.
- Exposed the same inventory as the read-only MCP/tool `project.manifest`,
  keeping the allowlist and approval policy consistent across API and stdio.

## Implemented foundations

- Six-agent registry and LangGraph agent router.
- LangGraph read-only inspection workflow: `git_status → ci_plan → quality_scan → project_manifest`.
- Read-only Git inspection for status, diff, and log.
- CI plan discovery without automatic installs or execution.
- Local Sandbox with `shell=False`, allowlisted runners, project-root
  containment, timeout, output limits, process cleanup, and audit JSONL.
- Typed tool registry with explicit permissions and human approval for
  execution tools.
- Stdio JSON-RPC MCP bridge exposing `initialize`, `tools/list`, and
  `tools/call` without bypassing tool policy.
- Frontend workflow controls: inspect project and approve a check before
  Sandbox execution.
- The frontend now exposes the backend workspace path and uses it consistently
  for Git/CI inspection and approved Sandbox checks instead of hard-coding
  `frontend`; this was verified by TypeScript tests and production build.
- Deterministic read-only quality scanning is available for Python and
  JavaScript/TypeScript through `/api/quality/scan` and the `quality.scan`
  MCP-style tool. It reports syntax errors, selected unsafe patterns, and
  conservative hardcoded-secret-like assignments, and
  the frontend displays the bounded summary and findings in Output.
- Selected-file path validation now rejects traversal, absolute, Windows, and
  sensitive paths before model context construction.
- Model-bound source, related files, agent code, diffs, and additional context
  now use explicit untrusted-source boundaries; this is a prompt-hardening
  control, not a claim of complete adversarial red-team coverage.
- Test generation now accepts an explicit `unit`, `integration`, `api`, or
  `regression` kind, and the frontend exposes the selector; real model quality
  for each kind still requires evaluation after fine-tuning.
- Privacy-preserving inference telemetry records successful request kind,
  model, latency, token counts, and status without prompts or source code;
  `/api/metrics/summary` and the frontend Metrics control expose aggregates;
  request failures are recorded as bounded failure events and telemetry I/O
  cannot fail an inference request.
- The metrics summary now includes overall and per-kind success rates,
  latency, and token aggregates; these remain local and bounded to the latest
  1,000 events.
- Added a reproducible report generator at `backend/generate_project_report.py`
  with JSON and Markdown outputs under `docs/`; it reads existing artifacts
  only and does not invoke the model, browser, or training job.
- GitHub Actions now uses read-only permissions and cancellable concurrency,
  compiles Python, validates the starter dataset cross-platform, and uploads
  backend coverage plus the frontend production bundle as artifacts.
- Added `/api/security/audit` and the `security.audit` read-only tool; it flags
  sensitive filenames by name only, reuses deterministic source findings, and
  exposes a bounded Security Audit control in the frontend.
- Telemetry events now carry an experiment manifest (`model_version`,
  `prompt_version`, `dataset_version`, `quantization`, and `context_limit`),
  and the frontend displays those fields with the local metrics summary.
- Backend HTTP requests now emit structured JSON logs with a correlation ID,
  method, path, status, and duration; prompts, source bodies, and headers are
  intentionally excluded.
- Added a model-free smoke demo and five-minute runbook covering local CI
  planning, quality scanning, Security Audit, and the MCP tool catalog.
- Added a read-only Deployment Plan endpoint/tool and frontend summary that
  detects Node, Docker, and GitHub Actions artifacts while requiring human
  approval for any future execution.
- Reproducible README, dependency pins, coverage commands, and GitHub Actions
  workflow.
- Added a no-inference benchmark comparison CLI at
  `backend/compare_benchmarks.py`; it produces per-agent deltas for baseline
  versus post-training reports and is covered by backend tests.
- Exposed the same bounded, read-only comparison through
  `/api/benchmarks/compare` and the frontend service for later Colab results.
- Added `/api/project/report` and a frontend `Report` control for one read-only
  project, telemetry, benchmark, and verification snapshot.
- Hardened `AgentRequest.file_path` to reject absolute, traversal, environment,
  SSH, certificate, and key paths; the project verifier now checks the report
  contract and confirms training was not touched.

## Explicitly not complete

- Docker/VM/network isolation; the current Sandbox is a local process boundary.
- Docker adapter integration is implemented but not operational on this host
  until Docker Desktop's Linux engine and the configured image are available.
- Direct browser verification of the generated-test validation controls is
  intentionally pending; the controls compile and the backend validation path
  itself is verified without opening a browser.
- Docker client `28.4.0` is installed, but `docker info` cannot connect to
  `dockerDesktopLinuxEngine`; strong container isolation is therefore not
  claimed.
- Remote GitHub publication and a remote CI run.
- Full security threat suite, LLMOps dashboards, and performance/resource
  benchmark coverage.
- Fine-tuning, quantization comparison, and ablation study.
- Final academic report and five-minute demo package.

## Local stop line before fine-tuning — 2026-09-23

- `scripts/release-readiness.py` reports `ready_for_finetuning`; this is a
  platform-readiness result, not a claim that training has completed.
- `scripts/demo-smoke.py` passed without model or browser calls, covering CI
  plan discovery, quality findings, sensitive filenames, and the allowlisted
  tool registry.
- The local project can now pause safely at the pre-fine-tuning boundary. The
  remaining training gate is intentionally fail-closed for the documented
  >2,048-token drop policy; license approval is not a project training
  requirement by explicit user decision, and large archive preparation belongs
  on Colab/Kaggle to avoid filling the workstation disk.
- Added `training/validate_license_review.py`; its six focused tests pass and
  the real ledger is correctly rejected because all eight entries remain
  pending manual approval.
- Added the optional `-TrainingGate` switch to `scripts/verify-project.ps1`;
  it runs the license ledger and final token/archive gate fail-closed without
  changing the normal platform verification path.
- Added read-only `/api/training/readiness`; it reports `blocked` with bounded
  errors for the current pending ledger and never starts training or reads
  model weights. Focused endpoint tests pass.
- Confirmed the reproducible benchmark protocol, baseline task registry, raw
  benchmark artifacts, and Git-project E2E read-only path; model-quality,
  resource, and ablation measurements remain post-training work.
- Added `scripts/performance-smoke.py` and a repeatable pre-training latency
  artifact for deterministic CI, quality, security, and manifest operations;
  model latency and GPU memory remain intentionally deferred.
- Added `training/prepare_all_archives.py` with sequential processing, an
  8-GiB configurable disk reserve, and the explicit drop-over-budget policy;
  its focused preparation test passes without writing project archives.
