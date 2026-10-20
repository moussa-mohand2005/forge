# Fine-tuning Readiness Implementation Plan

> Execute incrementally with test-driven-development and verification-before-completion. User approved the five-part preparation scope and autonomous execution; no browser tests or local training.

**Goal:** Make Forge's context, evaluation, isolated test execution, real dataset preparation and cloud fine-tuning workflow ready for a trustworthy experiment.

**Architecture:** Reject incomplete or malformed inference outputs at the API boundary. Select project context within a measured token budget. Evaluate generated artifacts in restricted containers, keep quality verdicts separate from transport/schema success, preserve dataset provenance and independent evaluation splits, and train only in a cloud notebook with resumable checkpoints.

**Tech stack:** Existing FastAPI/Pydantic/httpx, React/TypeScript/Vitest, Python/pytest, Docker, Unsloth/QLoRA in Colab/Kaggle.

**Spec:** `docs/research/project-audit-and-dataset-strategy-ar.md`, especially sections 2, 5–8, plus the approved five-part preparation scope in the conversation.

## Constraints and completion evidence

- No browser UI tests; command-line tests only. No model training on this computer.
- Preserve local files and old benchmark results. This directory is not a Git repository; do not initialize or commit without a separate reason.
- A copied directory/subprocess is not a security sandbox. Containers must restrict network, capabilities, mounts, processes, memory, CPU and time; fail closed when Docker is unavailable.
- Dataset source/commit/license/split and human versus synthetic origin must be recorded. No public benchmark test examples in training.
- No expensive downloads or cloud jobs silently launched. Prepare and validate small real samples first.
- Full completion requires verified sandbox execution, real accepted data, and a cloud training smoke test, not merely notebook syntax or mocked tests. External resource unavailability remains an explicit unfinished gate.

## 1. Inference response integrity

Files: `backend/app/llm_client.py`, new `backend/app/model_output.py`, new `backend/tests/test_model_output.py`.

- [x] Write regression tests exercising real API/client code with only HTTP inference replaced: length finish reason, malformed/nested JSON, missing fields, invalid severity/line, valid JSON and fenced JSON, complete chat, malformed usage.
- [x] Run `python -m pytest backend/tests/test_model_output.py -q`: red evidence was 22 failures and 4 passes before implementation.
- [x] Introduce strict validated model-output contracts. Only `finish_reason=stop` is complete. Convert output errors to the existing controlled 503 path, reject raw fallback and missing fields, preserve valid API success shape.
- [x] Re-run all backend tests: 37 passed after evaluation integration. Syntactically accepted tests are not labeled executable/correct.

## 2. Evaluation integrity

Files: new `backend/app/evaluation.py`, tests `backend/tests/test_evaluation.py`, `scripts/run-baseline.ps1`, `benchmarks/README.md`.

- [x] Reproduce the saved truncated tests being counted as pass; regression test now rejects that exact saved artifact.
- [x] Replace keyword success with explicit fail/review outcomes and narrow known-clean-fixture pass; structure checks cannot claim semantic correctness. Successful HTTP results record source snapshots/hashes and effective requests.
- [ ] Add exact empty-findings checking for clean fixtures; evaluate bug locations against labels with review needed for semantic matching. Executable test verdicts depend on task 4.
- [x] Run evaluator against the saved truncated artifact without modifying it; run the actual PowerShell 7 script with a controlled HTTP-response substitute. Native Windows PowerShell 5 subprocess repeatedly timed out in this environment and still needs separate diagnosis; no claim of verified PowerShell 5 compatibility.

Progress checkpoint: live Qwen has not been invoked; output budgets are unchanged and truncation is now rejected, not eliminated. Docker executable is available, but `docker info` reports the Linux engine pipe missing. Remaining context, sandbox, data and cloud gates are not complete. No training or new dataset download has run.

## 3. Context selection and budgeting

Files: `frontend/src/App.tsx`, `EditorWorkspace.tsx`, new context utility/tests, API types/schemas and client.

- [ ] Test imported types/relative dependencies, runner config and example tests selection, secret/path exclusions and size bounds.
- [x] Pass selected relevant files to the API, separating untrusted context from instructions. Respect complete file boundaries, report excluded context.
- [x] Use inference tokenizer/template endpoints for actual input-token budget and reserve output space; fail explicitly on oversized required context instead of silent truncation.
- [x] Verify frontend tests/build and backend HTTP-contract tests without opening browser: 48 backend tests, 18 frontend tests, build success. Live server props/template/tokenize verified; actual complete_chat returned OK (79 prompt / 2 completion tokens).

Context follow-up: collection currently resolves relative JS/TS imports and nearby configuration/test files. Python imports, TS aliases, embedded-secret scanning and an ergonomic way to trim optional context still need work. Oversized requests fail explicitly, not silently discard context. Character caps are admission limits, not token estimates.

## 4. Isolated executable evaluation

Files: isolated runner module/tests, Dockerfiles, CLI and benchmark integration.

- [ ] Verify available Docker runtime before choosing integration commands.
- [ ] Test fail-closed behavior, path/symlink exclusions, no host shell interpolation, resource limits, timeout cleanup and evidence capture.
- [ ] Build pinned runner environments for controlled Python and TS fixtures; run generated tests only inside restricted containers against copies, without host secrets or Docker socket mounts.
- [ ] Prove valid tests pass, malformed tests fail, bug-sensitive tests fail before/pass after a known fix, and timeout/network restrictions hold. Record coverage separately from correctness.

## 5. Real data and cloud preparation

Files: `training/` source catalog, extraction/validation tools/tests, cloud notebook and guides.

- [ ] Pin license-reviewed real sources and retrieve a small bounded sample. Preserve attribution, repo/commit/path and target origin.
- [ ] Detect duplicates and split leakage across repos/forks; isolate held-out benchmarks. Verify tests in the sandbox; produce accepted/rejected manifest with reasons.
- [ ] Build a reproducible pilot corpus; keep synthetic format examples clearly separate.
- [ ] Prepare Colab/Kaggle QLoRA notebook for Qwen2.5-Coder-7B-Instruct with pinned compatible environment, GPU guard, dataset validation, checkpoints/resume, metrics and adapter export.
- [ ] Verify notebook/code offline; conduct cloud GPU smoke test only with available user account/session. Document required login/resource gates honestly.

## Final audit

- [ ] Existing backend/frontend/sample app tests and builds pass.
- [ ] Frozen baseline measures real outcomes; no keyword-only pass.
- [ ] Context budget and output completion verified with live inference when available.
- [ ] Restricted executable evaluation demonstrated.
- [ ] Real licensed pilot data and disjoint evaluation manifests verified.
- [ ] Cloud notebook smoke test demonstrated; no local fine-tuning.
- [ ] Checklist updated with evidence; unfinished gates remain unchecked.
