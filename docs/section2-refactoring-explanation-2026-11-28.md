# Section 2 — refactoring and code explanation (28/11/2026)

`scripts/eval_refactoring.py`, evidence in `docs/section2-refactoring-20261128/`. Base model
(Qwen2.5-Coder-7B-Instruct Q4_K_M, llama.cpp b10999, CPU; refactoring and explanation requests use the
base model in Forge), temperature 0, seed 17.

**Inputs:** deliberately messy but correct implementations of the 8 fixed Python tasks (nested ifs,
`== True`, manual index loops, redundant temporaries); they pass the hidden tests (8/8).

**Refactoring** ("for readability and maintainability, same behaviour, name and signature"):

| | Messy input | Refactored by the model |
|---|---|---|
| Hidden tests passing (Docker sandbox) | 8 / 8 | **8 / 8** |
| Non-blank lines (8 functions) | 125 | **71** (−43 %) |
| Decision points | 39 | **19** (−51 %) |
| Mean maximum nesting depth | 2.75 | **1.62** |
| Time per request (CPU) | — | 13–27 s |

Caveat found by reading the output: the refactored `merge_intervals` sorts and edits the caller's list
in place, whereas the input copied it first. The hidden tests do not check side effects, so this
behaviour change passes; tests that compare the input before/after would catch it.

**Explanation** ("explain in two sentences, do not rewrite"): 8/8 answers name the function or its
main behaviour, 0/8 rewrote the code. Example (clamp): "This function clamps a value `x` between a
lower bound `lo` and an upper bound `hi`, returning `x` if it is within the bounds, or the nearest
bound if it is outside." The check is shallow (topic words), not a correctness grade.

## Task coverage of the evaluation, all with real samples

| Task type | Where measured |
|---|---|
| Generation | HumanEval, MBPP (`docs/section11-final-benchmark-2026-11-28.md`); 8 Python tasks |
| Completion | HumanEval prompts are function stubs to complete (same report) |
| Explanation | this report; documentation agent (`docs/section3-training-2026-11-23.md`); UI S3 |
| Refactoring | this report |
| Bug / vulnerability detection | PrimeVul 100 + 100 (final benchmark); debugging agent diffs |
| Test generation | 50 HumanEval suites with pass rate and coverage (final benchmark); test-generation agent |
