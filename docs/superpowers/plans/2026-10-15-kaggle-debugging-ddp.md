# Kaggle Debugging DDP Notebook Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Implement inline, TDD, one fresh final review.

**Goal:** Deliver a French, self-contained notebook that actually launches the user-authorized Debugging QLoRA run on two Kaggle T4s, with resumable checkpoints and Kaggle-only persistence instructions.

**Architecture:** Embed small audited Python modules in the notebook. Parent prepares pinned inputs/token IDs and downloads one pinned model; torchrun starts two ranks loading that same cache on their local GPU. Trainer saves full state; hash-complete checkpoints can be restored from attached prior Kaggle Outputs. No local model download or training.

**Tech Stack:** Existing Python/nbformat/pytest, PyTorch, Transformers, PEFT, Accelerate, bitsandbytes. No Unsloth migration, no new external account.

**Spec:** Latest user request: new notebook, automatic model/data setup and training, Forge Debugging Training uploaded again. Earlier binding requirements: two GPUs, French cells, no semantic re-review, Kaggle-only saving and resume, keep completed baseline separate.

## Global Constraints

- Pin Qwen/Qwen2.5-Coder-7B-Instruct revision c03e6d358207e414f1eca0bb1891e29f1db0e242 and the existing tokenizer hashes.
- Existing Debugging source: 756 Train,31 Validation,11 Test. Read/format Train and Validation only; no source code execution and no semantic approval claim.
- 2048 maximum rendered tokens, assistant-only labels, no truncation. One epoch default, rank16/alpha32, FP16/NF4, batch1/rank, accumulation8, AdamW8bit, seed42.
- Require world_size=2 and rank-local device_map; no DataParallel/automatic single-GPU fallback.
- Full checkpoints include optimizer/scheduler/scaler when present, per-rank RNG, Trainer state and data/model/config identity. Refuse corrupt, incompatible, ambiguous or incomplete resume.
- Save at first optimizer step and every10 optimizer steps; save on graceful stop and epoch end. Stop by elapsed session budget9h measured from first notebook cell. No promise of saving during a hard kill; Kaggle Outputs become durable after successful version completion.
- Download/cache outside /kaggle/working; save adapters/state/logs/config inside /kaggle/working/forge-debugging. No external pushes or credentials. Save & Run All is a fresh session.
- User explicitly accepts current data for this experiment; do not reopen semantic review or reuse the old global approval gate to block requested preparation. That does not establish target correctness.

## Review Focus

1. GPU0 hardcoding, mismatched rank environment, one-rank checkpoint calls causing collective deadlocks.
2. Resume missing RNG/optimizer/scaler, modified source/config/code, older best path, state loading vulnerabilities.
3. ZIP vs Kaggle-extracted input handling, unexpected bytes, accidental Test use or silent token truncation.
4. Saving without completed marker, ambiguous prior outputs, misleading persistence guarantees, deadline excluding download time.
5. Notebook depends on previous variables/working tree, auto-reruns baseline, installs change Torch, or local tests start model training.

## Task 1 — bound inputs and checkpoint helpers

Files: training/kaggle/debugging_data.py, debugging_checkpoint.py; backend/tests/test_debugging_kaggle_data.py, test_debugging_kaggle_checkpoint.py.
Interfaces: load_rows(source) -> train/validation rows with exact split hashes; prepare_records(rows,tokenizer) -> encoded records via existing formatter. seal_checkpoint(path,binding,world_size,require_scaler) writes complete marker only after required state present; verify_checkpoint verifies every file; find_resume(roots,binding) selects only complete compatible state and refuses ambiguous ties.
- [ ] Write and observe RED for zipped/extracted source, changed bytes/Train flags, no Test read, formatting limits; checkpoints complete/state requirements/tampering/paths/ties.
- [ ] Implement and verify GREEN with synthetic fixtures plus actual source CPU-only formatting. No Git repository: no Git-only automation/commits.

## Task 2 — two-rank runtime

File: training/kaggle/train_debugging_ddp.py; backend/tests/test_debugging_ddp_runtime.py.
Interfaces: rank_device(env)->local rank after validating world/ranks; trainer_options(config)->TrainingArguments-compatible dictionary; deadline_reached(start,now,budget)->bool; checkpoint callback all-rank collective then rank0 sealing, JSONL logs.
- [ ] RED tests for rank0/1 mapping, bad environment, full-save options, wall-clock stop; implement GREEN.
- [ ] Wire exact tokenizer preparation, rank-local NF4 model, PEFT adapter, HF Trainer, bounded run, full-state checkpoint and final adapter export. Never train on local host.

## Task 3 — standalone notebook and handoff

File: training/kaggle/build_debugging_notebook.py, Forge-Debugging-QLoRA-2GPU.ipynb; tests test_debugging_notebook.py; French usage doc and checklist entries.
- [ ] RED notebook structure/embedded module identity/CPU extraction and setup execution tests, then generator GREEN.
- [ ] Generate notebook and validate syntax/nbformat, inspect actual source preparation, run full backend suite, fresh read-only final review and TDD fixes.
- [ ] Mark only delivered/tested work complete in main checklist; DDP runtime, successful optimizer steps, GPU resume and quality remain unverified until Kaggle evidence arrives.

## Progress ledger

Ruling: User has already requested direct action, current data accepted for experiment and two GPUs. No further design questions. Preserve existing stack; no new external backup account. If wrong: runtime fails closed rather than substitutes a different training setup.
Pre-flight: Task1 produces encoded inputs/checkpoint binding consumed by Tasks2/3. Task2 uses existing assistant-only formatter, not old single-device StoreTrainerMixin. Task3 embeds exact source modules so it needs only notebook and uploaded dataset.

Delivered: standalone French notebook and usage doc, exact input selection, full-state hash-sealed checkpoint/resume helpers, two-rank runtime. CPU formatting verified all 756 Train / 31 Validation examples without truncation (max 2048 / 2045). Focused tests: 29 passed, including notebook validation, embedded-source identity, checkpoint corruption and v5 kwargs/nonfinite metrics/shared-deadline regressions. RED observed before corresponding fixes.

Independent read-only review identified three issues, all addressed: Transformers 5.16.1 removed kwargs replaced/removed; nonfinite metrics serialized explicitly rather than interrupting saving; pre-training deadline reduced across both ranks. Notebook regenerated after fixes. Actual GPU optimizer/memory/resume and Kaggle output persistence are not yet verified. Initial full backend run: 556 passed, 4 skipped, one unrelated network refusal classification test returned timeout rather than transport_error; fresh final run pending.
