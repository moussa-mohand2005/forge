# Dataset blocker repair implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement task-by-task.

**Goal:** Repair the audited split leakage and Code Review prompt/target contracts in a new, verifiable bundle, without claiming semantic training approval.

**Architecture:** Stream immutable prepared archives twice. First group connected Code Review examples by normalized repository, source identity, original-code hash and exact code/diff payload; group Code Analysis by normalized repository. Keep only examples originally in their group's highest-priority split (test > validation > train); do not relocate any example. Rewrite Refinement and Diff Quality instructions, recount changed conversations with the local tokenizer, drop over 2,048 tokens, independently verify the new bundle.

**Tech Stack:** Existing Python, zipfile, pytest, local Transformers/Qwen tokenizer.

**Spec:** User request to repair the blockers; docs/semantic-audit-20261012/README.md.

## Global constraints

- Source archives and historical reports remain untouched.
- No training, data-code execution, external uploads, or synthetic full-file targets.
- Preserve source labels exactly; replace unsupported high/low-quality interpretations with source-label prediction.
- Refinement returns a revised diff excerpt, not a complete file; remove solution-bearing Change context.
- Log excluded record IDs, original splits and reasons; retain provenance and source record IDs.
- Keep semantic uncertainties, near-duplicate/benchmark contamination and source training_ready=false flags visible.

## Review focus

Transitive grouping; URL/case/.git and project-slug aliases; missing provenance; stale token caches after edits; no overwrites or source mutations.

## Task 1 — repair engine and regression coverage

Files: training/repair_dataset_blockers.py, backend/tests/test_repair_dataset_blockers.py; training/colab/build_code_review_notebook.py and its generated notebook.

Interfaces: repair_bundle(source_dir, output_dir, token_counter, max_tokens=2048); audit_group_separation(bundle_dir); rewrite_contract(name, row).

- [x] Write regression tests using real miniature ZIPs for transitive groups, held-out priority, aliases, missing metadata, corrected prompts/unchanged targets, token recount/drop, and overwrite rejection.
- [x] Run pytest and observe failures before implementation.
- [x] Implement connected grouping, exclusions, contract repair, independent output scan and manifest/gate generation.
- [x] Run targeted and full backend tests; 11 targeted and 278 full-backend tests passed. Patch producer contracts and regenerate the notebook to prevent future regeneration of the same prompt mistakes.

## Task 2 — actual bundle and evidence

- [x] Run against datasets/training-ready-20261012 into datasets/training-repaired-20261012 with the same local Qwen tokenizer.
- [x] Verify every output, archive/source SHA256, no cross-split group keys and token/schema gate; preserve unresolved semantic blockers.
- [x] Record counts, sampling spot checks and limitations in docs/dataset-blocker-repair-2026-10-12.md; check off only verified fixes in the project checklist.
- [x] Fresh independent code review, fix important findings with regression tests, then final verification.

## Execution ledger

Ruling: Work in the current folder because it is not a Git repository; do not initialize Git or create a worktree. Keep all old artifacts recoverable. The user's earlier request to work directly without prolonged planning controls execution; this plan records the implementation rather than requesting another planning round.

Ruling: Prefer conservative exclusion from a new derived bundle over moving Train records into held-out splits. This costs retained training examples but preserves the identity of evaluation records.

Task 1: complete — 10 initial regression failures before implementation; all 10 passed after implementation. Actual indexing exposed missing repository metadata in 38,038 Comment Generation and 33,529 Diff Quality records. A quarantine regression and notebook-producer regression failed, then passed after implementation. Full backend: `python -m pytest backend/tests -q` → 278 passed in 38.05s.

Ruling: Quarantine records lacking repository provenance instead of treating an unknown repository as safe. Log each ID/reason, leave source archives intact, and retain a future recovery task for source metadata. This costs 71,567 candidate rows unless reliable provenance is recovered; inferring it from weak hints would falsely certify repository separation.

Final review: Independent reviewer Epicurus found no concrete repair-engine blocker; found three notebook producer bugs: repeated `open('w')` truncation via setdefault, same-size stale archive caching, and overwriting task outputs on rerun. All three were reproduced with synthetic fixtures and fixed in one pass: one exclusive handle per split, content-SHA256-verified cache copy, and exclusive task-directory creation. Generated notebook refreshed. Targeted suite: 16 passed, including already-corrected-contract support (two RED→GREEN cases) for outputs of the fixed producer.

Final: Ruling: Reviewer declined actual bundle acceptance/token measurements and semantic/license/fuzzy contamination claims. Main independently verifies the emitted corpus, exact payloads, repository overlap, source/target/split accounting and fresh token samples. Semantic target execution and fuzzy/benchmark clearance remain explicitly pending; no training approval or new license condition is inferred. The historical source archives are not assumed to have suffered the notebook defects merely because its generator had them.

Final fix verification: `python -m pytest backend/tests -q` → 283 passed in 34.13s (16 repair regressions). No deferred minor review findings. No Git commits or worktree operations are possible/needed in this non-Git folder.

Task 2: complete — actual repair process and independent full source/output audit passed. Retained 580,676; excluded 75,517, including 71,567 without repository metadata, 3,635 split conflicts and 315 newly over-budget records. No source changes, target edits or split moves. Main audit: 326,153 keys, zero conflicts; independent exact-payload/repository checks: zero cross-split groups, all records accounted, 96 fresh tokenizer spot checks passed. Token gate ready=true/errors=[]. Training explicitly not approved; remaining semantic tasks retained in checklist. Final suite after declaring nbformat test dependency: 283 passed in 33.62s.
