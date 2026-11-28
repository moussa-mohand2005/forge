# Section 2 — reference against larger models (28/11/2026)

## Why published numbers, not a new run

A larger model could not be run fairly here: Qwen2.5-Coder-32B needs ~20 GB even in Q4 (this laptop
has 16 GB RAM, ~6 GB free with Forge running), Kaggle's T4 (15 GB) and the weekly quota were used for
training and the final benchmark, and sending the test sets to closed APIs would break the
local-only rule of the project. The reference is therefore the model authors' own evaluation table,
which uses the same benchmarks.

Source: Qwen2.5-Coder Technical Report, arXiv 2409.12186, **Table 16** ("The performance of different
instruct models on code generation by HumanEval, MBPP, bigcodebench and livecodebench"), read from the
PDF on 28/11/2026. Section 7.1 states the instruct models were assessed with the EvalPlus dataset.

| Model | Size | HumanEval | HumanEval+ | MBPP | MBPP+ |
|---|---|---|---|---|---|
| Qwen2.5-Coder-7B-Instruct (published) | 7B | 88.4 | 84.1 | 83.5 | 71.7 |
| Qwen2.5-Coder-32B-Instruct (published) | 32B | 92.7 | 87.2 | 90.2 | 75.1 |
| DS-Coder-V2-Instruct (published) | 21/236B | 85.4 | 82.3 | 89.4 | 75.1 |
| GPT-4o-2024-08-06 (published) | — | 92.1 | 86.0 | 86.8 | 72.5 |
| Claude-3.5-Sonnet-20241022 (published) | — | 92.1 | 86.0 | 91.0 | 74.6 |
| **Ours: Qwen2.5-Coder-7B-Instruct, 4-bit NF4, greedy** | 7B | **88.4** [83.5, 92.7] | — | **82.1** [77.4, 86.8]* | — |
| **Ours: same + Forge LoRA V3** | 7B | **57.3** [49.4, 65.3] | — | **72.8** [67.7, 77.8]* | — |

\* Ours is MBPP *sanitized* test (257 problems, `google-research-datasets/mbpp`); the published MBPP
column is the EvalPlus MBPP set, so the MBPP rows are close but not strictly comparable. HumanEval is
the same 164 problems. Our numbers: `docs/section11-final-benchmark-2026-11-28.md`.

## Reading

- Our harness reproduces the authors' HumanEval score exactly (88.4 vs 88.4), even with the 4-bit base
  used for training; this validates the evaluation code and shows 4-bit costs nothing measurable here.
- The base 7B model is within ~4 points of the 32B model and of GPT-4o / Claude 3.5 Sonnet on
  HumanEval, and above DS-Coder-V2 (236B MoE).
- The fine-tuned adapter falls well below all of them on general code generation (forgetting); it is
  used in Forge only for the five agent formats it improves.

## Limits

Published numbers come from the authors' environment (full-precision weights, their prompts and
harness); only HumanEval is directly comparable. No larger model was executed by us, and no closed
model saw our data.
