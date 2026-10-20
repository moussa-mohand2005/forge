# Section 6 Tests and Sandbox Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans inline. Steps use checkboxes for tracking.

**Goal:** Finish all five requirements of checklist section 6 with real generated-test execution and live Linux Docker isolation evidence.

**Architecture:** Keep the existing Python/FastAPI test and sandbox APIs. Generated tests must execute in an approved, fail-closed container rather than the non-isolated host runner. Use project-owned representative Python/Node fixtures, baseline/fixed/mutant runs and coverage reports, without touching training or user source files.

**Tech Stack:** Python, pytest/coverage, Node/Vitest, Docker Desktop Linux/WSL2, existing local GGUF inference.

**Spec:** `checklist_llm_software_engineering_project_ar.md`, section 6 (all five unchecked bullets).

## Global Constraints

- No training, publishing, host security weakening, user-data deletion or system restart.
- Existing non-Git checkout retained; no commits/worktrees artificially created.
- Run only synthetic bounded adversarial probes in disposable containers; no real secrets or destructive host probes.
- Network disabled at runtime; images/dependencies may be downloaded during trusted image build only.
- Failed/blocked generations and environment errors remain in reports, not discarded from denominators.
- Docker runtime unavailable is a blocker to full completion, not a reason to relabel static tests as live evidence.

## Review Focus

- Approval must be enforced before any generated file creation, even when called without the HTTP route.
- Linked test parents must not write outside the selected workspace.
- Failed or cancelled execution must remove only its own named container and temporary files.
- Capture stdout/stderr within a hard bound; resource limits must be verified from the running container, not command strings alone.
- Real tests must call real code and distinguish intended assertion failures from imports/dependencies and runner failures.

### Task 1: Production runner boundary

Files: `backend/app/generated_tests.py`, `backend/app/docker_sandbox.py`, `backend/app/main.py`, related backend tests, Python/Node Dockerfiles.

Interfaces: preserve `DockerSandboxRequest` / `SandboxResult`; add async cancellation-safe Docker wrapper for API/generated-test consumers. `GeneratedTestRequest` retains existing API fields. Never fall back to host execution when Docker is down.

- [x] Add regression tests for direct approval bypass, linked parent escape, container execution, non-root/no-pull/swap policy and cancellation cleanup; observe RED.
- [x] Implement the smallest fixes and runtime-required image packages.
- [x] Run sandbox/generated/API regression tests; preserve unrelated existing edits.

### Task 2: Live engine and isolation gate

Files: `scripts/verify_section6_isolation.py`, local evidence under `docs/section6-20261017/`.

Interface: `verify_section6_isolation.py` builds/uses local approved images, generates JSON with per-probe command/status/expected/observed plus image digests/engine identity; nonzero gate if any required probe blocked/failed.

- [x] Start installed Docker Desktop, verify Linux engine, build Python/Node images with minimal build context.
- [x] Execute real bounded probes for network, readonly root/workspace, non-root/capabilities, CPU/memory/PIDs limits, timeout and cancellation cleanup.
- [x] Inspect containers while alive and prove no task-owned container remains after success/failure/timeout/cancellation.

### Task 3: Representative generated-test quality evaluation

Files: `evaluation/section6/` fixture sources/specs and `scripts/evaluate_section6_tests.py`, associated behavior tests.

Interface: reproducible evaluator stores actual model identity/prompt/settings/raw generated code, then runs the same tests against buggy, corrected and bounded mutant fixture copies. Record test collection, assertion vs environment failures, compilation/typecheck where applicable and JSON coverage.

- [x] Establish Python and TypeScript/Node fixtures for Unit, Integration, API and Regression with ground-truth behaviors, isolated fake data and genuine local request execution (not mocked handlers).
- [x] Generate using the real original local model with test_kind passed; do not hand-author replacements and call them generated.
- [x] Execute in containers, check non-vacuity via intended bug/mutant detection, extract coverage and differentiate dependencies/runner errors.
- [x] Preserve failures, document sample size/limits; platform tests alone are not model quality. Final: 7 accepted / 1 rejected; evaluation complete, not a 100% model-quality claim. The candidate gate still rejects the bad example.

### Task 4: Verify, review, document

- [x] Run focused backend checks and frontend build; reuse recorded full-suite/frontend tests per the user's 20/10 request to minimize reruns. 29 focused checks, then only classifier 3 and agent boundary 1 after their fixes. Existing full-suite failures remain named in the ledger.
- [x] One independent security/quality review, fix Important findings with RED→GREEN checks.
- [x] Requirement-by-requirement completion audit; update checklist only with linked evidence. No Windows intervention remains required. See final ledger and `docs/section6-tests-sandbox-2026-10-20.md`.
