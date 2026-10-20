# Section 5 — quality measurements implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Track verified steps below.

**Goal:** Start section 5 with reproducible read-only quality metrics exposed by the existing scan API.
**Architecture:** Preserve existing findings and add a separate metrics module; use Radon for Python complexity/maintainability and isolated Ruff stdin analysis for selected coding standards. Report normalized exact-line duplication for supported languages and a clearly labelled debt proxy, never invented remediation hours.
**Tech Stack:** Python, FastAPI/Pydantic, Radon, Ruff, pytest; existing TypeScript client.
**Spec:** checklist_llm_software_engineering_project_ar.md §5.

## Global constraints
- No fine-tuning, no model server launch, no source auto-fix, no Git initialization/publishing.
- Existing user asks for fast execution and minimal targeted tests: implement directly in this session, avoid full-suite reruns.
- This is the first measurable increment, not completion of all section 5: model ground-truth comparison and verified vulnerability fixes remain unchecked.
- Missing tools, syntax errors, unsupported languages and scan limits must be visible; never turn missing measurements into zero.
- No external project config or source imports/execution during static analysis.

## Review focus
- Malformed Python must not prevent valid files being measured.
- TypeScript must not receive fabricated Python complexity/MI.
- Duplicate counts must use a union of physical lines (not double-count overlapping windows).
- Dependency/cache directories and links must be excluded before traversal.
- Existing API consumers must keep their original fields.

## Task 1: Measured quality API
**Files:** backend/app/quality_metrics.py (new), backend/app/quality.py, backend/tests/test_quality_metrics.py (new), backend/requirements.txt, frontend/src/types.ts.
**Interfaces:** analyze_sources(sources: dict[str, str]) -> dict; paths are workspace-relative, content is already bounded by scan traversal. QualityScanResult.metrics is additive.
- [x] Write behavioral tests for branch complexity=2, syntax/unsupported reporting, Ruff unused import, overlap-safe duplicate lines and API integration.
- [x] Run targeted tests RED, implement the module and scan integration, run targeted tests GREEN.
- [x] Save real backend/app read-only metrics and document supported scope/tool versions/limitations.
- [x] Update only verified checklist progress; retain model comparison and functional security evaluation as remaining.

## Execution record
- Non-Git checkout confirmed. No commits/worktree automation possible; preserve artifacts in place.
- Existing Python venv has Ruff 0.15.22; Radon absent at initial inventory.
- Ruling: this turn delivers the static measurement increment first, not a silent claim that all four section-5 requirements are done. Cost: model comparison remains future work, explicitly listed.
- Verification: 18 targeted backend tests pass; frontend production build passes (existing chunk-size warning); new-file Ruff check passes. Full suite deliberately not rerun per user's minimal-test preference.
- Fresh reviewer: five material findings verified and fixed (streaming discovery, directory access errors, null/coverage aggregates, closures, case-insensitive Python). Tests for new failing conditions observed RED→GREEN; existing branch/API tests remain green.
- Minor deferred: no new live symlink/junction creation test; no claim that this increment certifies race-safe filesystem isolation.
- Ruling on declined-to-judge: model accuracy and functional security remain open; remediation hours explicitly unavailable; dependency advisory audit belongs to section 9. Cost: static indicators must not be read as these validations.
