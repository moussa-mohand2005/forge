# Section 11 — final benchmark, base vs fine-tuned (Kaggle 2×T4, 27–28/11/2026)

Notebook `datasets/final-benchmark.ipynb`; raw generations, logs and the full report in
`benchmarks/results/final-benchmark-20261128/` (zip SHA-256 `2999b0c2889b7edb…`). Same 4-bit NF4
base for both models; the fine-tuned model is base + V3 LoRA. Base on GPU 1, fine-tuned on GPU 0.
Greedy decoding unless noted; sampling T = 0.8, top-p 0.95, 5 samples; 95 % bootstrap intervals over
problems (1,000 resamples). Generated code ran in a subprocess with a timeout inside the Kaggle VM.
The first run stopped at the last job (GPU out of memory on long C functions); the notebook was fixed
(smaller batch, one-by-one fallback) and resumed from the saved generations; no item was skipped.

## Code correctness (external benchmarks, never trained on)

| Metric | Base | Fine-tuned |
|---|---|---|
| HumanEval pass@1, greedy (164) | **0.884** [0.835, 0.927] | **0.573** [0.494, 0.653] |
| HumanEval pass@1, 5 samples (unbiased) | 0.850 | 0.459 |
| HumanEval pass@5 | 0.939 [0.902, 0.970] | 0.823 [0.762, 0.878] |
| Spread of pass rate over the 5 samples | 0.829 – 0.878 | 0.421 – 0.494 |
| MBPP pass@1, greedy (257) | **0.821** [0.774, 0.868] | **0.728** [0.677, 0.778] |

Failure types, HumanEval greedy — base: 18 wrong answers, 1 runtime error; fine-tuned: 47 wrong
answers, 9 undefined names, 7 runtime errors, 6 missing modules, 1 syntax error.

**Hallucination rate** (a missing module or a missing attribute of a real module, over all
executions): base 0 % on every job; fine-tuned 3.7 % (HumanEval greedy), 2.8 % (sampled), 0 % (MBPP).
Undefined names (e.g. `combinations` used without `from itertools import combinations`) are counted
separately: fine-tuned 9/164 on HumanEval greedy, base 0.

**Reading — catastrophic forgetting.** The adapter costs 31 points of HumanEval pass@1 and 9 points
on MBPP, with non-overlapping intervals. The fine-tuned model writes code in the style of its
training targets (`from typing import *` / `from collections import *` headers, raw code without a
fence) and more often forgets imports or gets the logic wrong. Forge already limits the adapter to the
five agent prompts it was trained on and keeps chat and generic code generation on the base model;
these numbers confirm that choice.

## Unit tests written by the model (50 HumanEval functions with a correct solution)

| Metric | Base | Fine-tuned |
|---|---|---|
| Suites where every test passes | 0.30 [0.18, 0.44] | **0.72** [0.60, 0.84] |
| Individual tests passing | 80.4 % | **91.6 %** |
| Mean line coverage of the solution | 91.7 % | 87.6 % |
| Suites that could not be collected | 4 | 4 |

The fine-tuned test-generation behaviour is clearly better: far fewer wrong assertions, at a small
coverage cost.

## Vulnerability (bug) detection — 100 vulnerable + 100 safe PrimeVul test functions

| | Base | Fine-tuned |
|---|---|---|
| Precision / recall / F1 | 0.497 / 0.84 / 0.625 | 0 / 0 / 0 |
| Accuracy | 0.495 [0.43, 0.57] | 0.49 [0.43, 0.56] |
| TP / FN / FP / TN | 84 / 16 / 85 / 15 | 0 / 100 / 2 / 98 |

Both are at chance accuracy: the base model flags almost everything, the fine-tuned one almost
nothing. Matches section 3 §5; Forge keeps code-analysis on the base model plus static checks.

## Ablations (section 12)

| HumanEval pass@1, greedy | Base | Fine-tuned | Mean prompt tokens | Mean output tokens (base) |
|---|---|---|---|---|
| Optimized prompt (Forge system prompt + format) | 0.884 | 0.573 | 199 | 152 |
| Standard prompt (user message only) | 0.878 | 0.640 | 171 | 296 |
| Reduced context (doctest examples removed) | 0.860 | 0.579 | 138 | — |

- **Prompt:** for the base model the optimized prompt keeps the same accuracy (0.884 vs 0.878) and
  halves the output (152 vs 296 tokens), i.e. the same quality at about half the generation time. For
  the fine-tuned model the standard prompt scores higher (0.640 vs 0.573).
- **Context:** removing the examples saves 31 % of the prompt tokens (199 → 138) for a 2.4-point drop
  on the base model (0.884 → 0.860; intervals overlap) and a negligible change on the fine-tuned one.

## Limits

One benchmark run per configuration (greedy is deterministic; sampling spread is reported). HumanEval
and MBPP are small, Python-only and partly memorised by many models; they measure general coding
ability, not the six Forge tasks. Execution happened on the Kaggle VM without a container. The
fine-tuned model was evaluated with prompts it was not trained on, which is exactly the forgetting
question; on its own agent prompts it improves (section 3).
