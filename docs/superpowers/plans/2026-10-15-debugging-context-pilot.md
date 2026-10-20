# Debugging Context Pilot Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans inline. Steps are tracked here.

**Goal:** Produce a separate, source-grounded Debugging pilot of up to 50 Train and 10 Validation records, with original sources, provenance, patch-application checks and unchanged source splits/answers.
**Architecture:** One preparation CLI downloads fixed-commit source files into an auditable cache, checks reference patches using git apply --check, embeds original-code excerpts and recomputes assistant-only formatting under the pinned tokenizer. New output directory only; no active-bundle or existing checkpoint edits.
**Tech Stack:** Python stdlib, git, existing tokenizer/formatter; bounded concurrent HTTP fetches, no dependency install.
**Spec:** User-approved five-step proposal and docs/debugging-train-audit-2026-10-15.md. Explicit user direction to proceed with minimal process/tokens supersedes extra approval rounds.

## Global Constraints

- Max 2048 tokens, no truncation. Drop over-budget records, do not alter answers or splits. Never read Test payload.
- Strip only exactly duplicated whole issue text; preserve code whitespace and original record identity.
- Source selection is oracle-assisted using reference changed-file paths and old hunk ranges, explicitly marked; never embed added/repaired code as original context. Not production retrieval/semantic approval.
- No generated/source code execution or training. git apply --check is applicability only. Docker unavailable: tests_executed=false.
- Verify pinned source archive/tokenizer hashes; manifests include source commit/file hashes and source mode.
- No Git checkout exists here; work inline in existing workspace, no Git init/worktree/commits. All deletions and old artifacts out of scope.

## Review Focus

Unsafe patch paths/modes; changed-file/old-line context leaking new code; false claims of semantic validation; partially written output mistaken as complete; cached data provenance and scope of source downloads.

## Task 1 — preparation and tests

Files: training/prepare_debugging_context_pilot.py; backend/tests/test_debugging_context_pilot.py.
Interfaces: deduplicate_issue(text)->(text,changed); parse_patch(text)->file records with safe old/new path and old hunk ranges; prepare_record(row,tokenizer,fetch)->record with verified original context; build pilot CLI with immutable output and report.
- [x] Tests RED: duplicate removal preserving indentation; unsafe paths; actual git application success/failure; source-only context; budget/Test rejection.
- [x] Implement, GREEN; run real pilot, verify retained rows/sources/splits/hashes and no changes to original dataset archive. Existing model files were not edited.
- [x] Full backend suite and focused final review; document unrelated failures and missing runtime tests honestly (suite NOT green; see ledger).

## Ledger

Ruling: fixed excerpts around old hunk spans (+8 lines) are context selection, not token-based truncation. Do not repeatedly shrink a prompt to force budget fit. Files/locations are oracle-assisted and flagged in messages/metadata/report. Keep complete original files in the audit cache; large examples excluded.
Ruling: prioritize shorter eligible examples with deterministic token-count/ID ordering; this biases pilot difficulty and will be reported. Attempt at most 200 Train candidates and all 31 Validation candidates. Target count is not a guarantee; report shortfall.

Ruling: restore exact raw parquet patch only when instance/repository/commit and stripped answer agree. Earlier cleaner used strip(), damaging significant trailing context in eight investigated examples; this is source restoration, not a new answer. Old artifacts remain immutable. Cost if wrong: a source-identity bug could corrupt targets; covered by restoration regression and independent source comparison.

2026-10-16 completion evidence:
- Cleaner now preserves patch/test_patch whitespace on future runs; not rerun against existing outputs.
- Two new restoration/cleaner regressions observed RED previously, then GREEN: focused suite 13 passed, 1 skipped (Windows symlink privilege).
- Fresh reviewer Bohr's four findings addressed: exact-indentation dedup, fixed-commit cache revalidation, parent-link containment, completion report after ZIP close. Regression coverage added. No second review dispatched.
- Reviewer declined artifact/runtime judgments: independent CLI verification covers all 60 records; no functional test or semantic approval is inferred. Runtime checks remain pending because Docker daemon is unavailable.
- New immutable artifact: datasets/debugging-context-pilot-20261016-v3. Independent verification: 60 patch checks; exact raw targets; source hashes/excerpts; Train/Validation lineage and repository separation; pinned tokenizer and 2048 limit; ZIP CRC/members; old dataset SHA unchanged. No Test payload read.
- Full backend suite: 2 failed, 572 passed, 5 skipped. Existing failures: test_debugging_notebook.py::test_relaunch_selects_saved_step_and_passes_allocator_to_fresh_workers (unfinished earlier notebook relaunch change); test_frozen_baseline_runner.py::test_connection_refusal_records_transport_error (Windows refusal classified timeout). Left outside this data-preparation scope; do not describe overall suite as passing.
