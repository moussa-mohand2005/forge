# Section 5 completion implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans, directly in this non-Git checkout.

**Goal:** Finish every remaining section-5 checklist requirement, without fine-tuning.
**Spec:** checklist_llm_software_engineering_project_ar.md §5.
**Architecture:** Extend static metrics using the installed TypeScript compiler's AST (no target code execution or target config loading). Freeze a labelled Python/TS development corpus before generation. Compare deterministic tools with actual original-model outputs using exact rule/location matching and count TP/FP/FN. Validate vulnerable and clean sources plus model fixes using hidden contract/security tests in the existing Docker sandbox.
**Tech Stack:** TypeScript compiler API, Python, pytest/Vitest, Docker, local Qwen GGUF.

## Constraints and review focus
- Real responses only; no hand-editing model patches to pass tests.
- Failed/malformed/timed-out generations count as unavailable/failed, never successes or clean negatives.
- Retain raw requests, responses, source hashes, model provenance and execution logs.
- Safe synthetic defects only. Exploit probes stay inside no-network disposable containers; no host execution of generated code.
- Same rules and ground truth for both detectors, case-level negative controls and exact line matching. Duplicate predictions count as FP, not repeated TP.
- TypeScript MI is an explicit experimental token/AST-derived indicator, not falsely branded as Radon or numerically comparable across languages.
- Do not touch Kaggle training or deploy/publish.

## Task 1: JavaScript/TypeScript static metrics
- [x] RED→GREEN tests for complexity, nested functions, loose equality, explicit any, syntax errors and safe read-only compiler parsing.
- [x] Add backend/app/typescript_quality.cjs and Python integration, tool provenance and scope.
- [x] Measure real frontend snapshot and document indicator formulas/rules.

## Task 2: Labelled comparison and fix validation
- [x] Freeze evaluation/section5/cases.json with positive/negative Python+TS fixtures, contracts and independent tests.
- [x] Implement resumable scripts/evaluate_section5_quality.py and deterministic scorer tests (duplicates, unknown rules, missing outputs).
- [x] Run original-model review/fix requests and save raw outputs; run vulnerable/clean/reference/model variants in Docker.
- [x] Calculate tool/model TP/FP/FN and patch success with denominators; retain rejected fixes and limitations.

## Task 3: Completion audit
- [x] Focused regression tests and one fresh independent review; fix material issues.
- [x] Update section5 report, README and checklist with evidence, no claim of universal correctness.
- [x] Inspect all requirements and actual final artifacts before completing goal; stop only task-owned model server.

## Ledger
- Previous turn: progress — metrics/API implemented, real measurements saved; not full completion.
- User now explicitly requests full completion. No reduction of scope: all remaining three checklist items are in this plan.
- No Git checkout: scripts requiring commits/worktrees are not applicable; retain this ledger in place.
- Task 1 complete: compiler metrics tests RED→GREEN; frontend source snapshot saved, 37 files measured. Added metrics UI and actual rendered-markup test RED→GREEN; 19 frontend tests pass, production build passes with existing >500kB warning.
- Task 2 complete: 12 actual model outputs preserved, no manual repairs. Final exact-line scores tools 6/1/2 and model 2/6/6; patches 3/4, control preservation 4/4. Failed path repair remains explicitly rejected.
- Review fixed: early-exit zero was not proof of completed tests (live negative Docker case rejected); unavailable static measurements no longer become available empty predictions; parser-token traversal fixed template comment SLOC; stable symlink and valid nested-path probes added. No new model sampling after changing acceptance protocol.
- Final tests: 25 backend targeted tests pass, 19 frontend targeted tests pass; full project suite not rerun per minimal-test request. New-file Ruff passes. Source-level symlink/junction scanner test remains a documented minor, distinct from the live Docker symlink security probe.
- Ruling: TS MI is a disclosed experimental compiler-token proxy, not a fabricated Radon result. Cross-language numerical MI comparison is disallowed; cost of ignoring this is misleading rankings.
- Ruling: rule-only diagnostic was added post-hoc to distinguish localization errors, never replaces the predeclared primary exact-line score. Cost of misusing the secondary number is inflated claims; report labels it explicitly.
- Declined-to-judge resolution: model identity bound by verified local process plus actual GGUF hash; execution and image identities bound by live runs/provenance; overall completion established by requirement audit, not the reviewer's unchecked claims. General security effectiveness is not established by this small corpus.
- Completion evidence audit passed: 12 unchanged raw responses, 20 source/test-bound variant executions, score recomputation, corpus/model/image/protocol hashes. Initial audit failed on stdout-only Vitest assertion lookup; original stderr showed actual assertion, parser corrected and audit passed without rerunning those tests.
- Final resource cleanup: PID 70200 verified by executable/model command line then stopped; no remaining Docker containers. All section-5 checklist requirements verified with final report and audit. No fine-tuning started or changed.
