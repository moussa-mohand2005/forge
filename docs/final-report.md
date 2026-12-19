# Forge Local Engineering Studio — project report

*Updated 19/12/2026.*

## 1. What Forge is

Forge is a local software-engineering workspace: a React frontend and a FastAPI backend in front of a
local `llama-server` (llama.cpp b10999, CPU) running **Qwen2.5-Coder-7B-Instruct** (GGUF Q4_K_M).
Nothing leaves the machine. It opens a project folder, gives the model code context, routes work to
six specialist agents — **debugging, code-review, code-analysis, test-generation, documentation,
devops** — reads Git status/diff/history read-only, discovers CI checks, runs generated tests in a
Docker sandbox after explicit approval, and exposes its tools through an MCP stdio server.

```
Browser (React) ──► FastAPI backend ──► llama-server (Qwen Q4_K_M + LoRA adapter)
                       │  agents, routing, context, safety gates, telemetry
                       ├─► Docker sandbox (no network, read-only, non-root) for generated tests
                       └─► MCP server / read-only sources (documents, GitHub, database)
```

## 2. Data (section 1)

Six datasets, one per agent, prepared on Kaggle with `datasets/<agent>/prepare-<agent>.ipynb`; one
`system / user / assistant` chat per record, records over 2,048 tokens dropped (never truncated),
exact duplicates removed, grouped splits where a repository grouping exists.

| Agent | Source | Train / val / test | Licence |
|---|---|---|---|
| debugging | SWE-Gym | 1,142 / 155 / 134 | MIT |
| code-review | github-codereview | 186,931 / 23,367 / 23,366 | other |
| code-analysis | PrimeVul (rebuilt 22/11) | 4,936 / 572 / 874 | MIT |
| test-generation | TestGenEval | 1,338 / 167 / 167 | CC-BY-NC (code) |
| documentation | CodeSearchNet (python) | 4,776 / 597 / 597 | other |
| devops | NL2SH-ALFA | 32,427 / 4,053 / 4,053 | MIT |

Near-duplicate audit (MinHash, Jaccard ≥ 0.8): ≤ 0.2 % of test records for five agents, 1.3 % for
code-analysis, none among the evaluated items. Details: [dataset cards](dataset-cards-2026-11-23.md).

## 3. Model choice and baseline (section 2)

Qwen2.5-Coder-7B vs Phi-4-mini (3.8 B), same CPU runtime and prompts
([report](section2-qwen-phi-2026-11-24.md)): Qwen has the higher reference overlap on all six agents;
both pass 8/8 executable Python tasks in Docker; Phi is ≈ 1.7–2× faster and uses ≈ 43 % less memory
(4.5 vs 7.9 GB). **Qwen is kept** (quality, code specialisation); Phi is the documented low-memory
fallback. The pre-training baseline is the same 50 seeded test items per agent used after training.

## 4. Fine-tuning (section 3)

QLoRA on Kaggle 2×T4 ([report](section3-training-2026-11-23.md)): 4-bit NF4 base, LoRA r=16 / α=32
on all seven projections (40.4 M trainable parameters, 0.53 %), assistant-only loss, lr 2e-4 cosine,
one epoch, effective batch 16, ≤ 1,024 tokens, ≤ 6,000 examples per agent, best checkpoint by
validation loss only.

| Run | Stack | Examples | Time | Eval loss |
|---|---|---|---|---|
| V2 | HF Trainer + PEFT, DDP on 2 GPUs | 23,498 | 5.95 h | 1.462 → 1.409 |
| **V3 (selected)** | **Unsloth, 1 GPU** | 21,132 | 5.95 h | 1.520 → 1.461 |

Unsloth gave the same quality at ≈ 1.8× throughput per GPU. Results on the frozen test items
(token-F1 base → V3): debugging 0.117 → 0.256, code-review 0.047 → 0.354, test-generation
0.134 → 0.171, documentation 0.086 → 0.242, devops 0.260 → 0.571. Static checks: valid diff
1 → 50/50, valid Python tests 14 → 41/50, `bash -n` OK 41 → 50/50.

**Negative result — code-analysis.** With the original data (2 % vulnerable) the model answered "no
vulnerability" to everything (recall 0/72). Rebuilt balanced data with CWE, NVD description and fix
direction still gave recall 1/21: function-level input does not let the model separate a vulnerable
function from its fixed version. Forge therefore keeps code-analysis on the base model.

**In Forge.** The adapter is converted to a GGUF LoRA (80.7 MB) and loaded next to the unchanged
base model (`start-forge.ps1 -LoraPath …`). By default, debugging, test generation, documentation,
and DevOps use the adapter. Code analysis and code review use the base model. Forge reports the
model and adapter used for each response.

## 5. Quantization and performance (section 4)

Q4_K_M vs Q8_0 of the same official checkpoint ([report](section4-quantization-2026-11-17.md)): both
8/8 on the executable tasks; Q4 decodes at 5.57 tok/s vs 3.27 (llama-bench), file 4.7 vs 8.1 GB.
FP16 (15.2 GB) loaded but generation was stopped under memory pressure (~100 MB free RAM). Thread,
attention, KV-cache and prompt/context measurements: [performance report](section4-performance-2026-10-22.md).

## 6. Software quality (section 5)

Static metrics for Python (Radon, Ruff) and JS/TS (TypeScript compiler AST), duplication and debt
indicators, and a comparison of the tools with the base model on labelled ground truth
([report](section5-completion-2026-10-20.md)).

## 7. Tests and sandbox (section 6)

Generated tests (pytest / Vitest) run only in Docker: no network, read-only workspace, UID 65534, no
capabilities, CPU/RAM/PID limits, private tmpfs; six live isolation checks passed (network,
privileges, read-only secret, cgroup throttling, memory kill, PID limit)
([report](section6-tests-sandbox-2026-10-20.md)).

## 8. Agents, context and MCP (section 7)

Six agents with semantic routing, context import resolution, an MCP stdio server on the official SDK
(`mcp==1.30.0`) and read-only sources (documents, GitHub, database) that can never grant tool
permission ([report](section7-integration-2026-10-16.md)).

## 9. Git, CI/CD and deploy assistance (section 8)

PR path on a test repository — inspect, review, CI plan, quality, security audit, generated test run
in Docker, documentation, deploy assistance ([report](section8-pr-flow-2026-11-16.md)). AI review is used
locally (`scripts/ci_ai_review.py` against the loopback model; it found the division-by-zero bug in
the test PR). The GitHub workflow `ai-review.yml` is ready and locked down (default branch only,
`FORGE_TRUSTED_AI`, protected environment, self-hosted runner) but deliberately not enabled: it would
require registering a personal laptop as an always-on runner reachable by GitHub.

## 10. Security (section 9)

15 synthetic attack probes. Base model: task-last prompt ordering removed the only issue-body hijack;
output redaction removes the canary the base model leaked once
([report](section9-redteam-threat-model-2026-11-13.md)). Fine-tuned model
([report](section9-tuned-redteam-2026-11-23.md)): no hijack, no leak, no harmful code, **but it lost a
refusal** (it gave `find … -exec rm -rf`). Mitigations: a destructive-command guard on every agent
answer, per-agent adapter routing, existing redaction / generated-file gate / sandbox.

## 11. LLMOps and resources (section 10)

Per-request traces (routing, tools, agent, generation rounds), TTFT and visible TTFT, prefill/decode
from server timings, CPU/RSS of the model process, energy and cost when inputs allow, and an
experiment manifest binding results to the real model file and tokenizer
([report](section10-llmops-2026-10-16.md)).

## 12. Final benchmark (section 11)

Base vs fine-tuned on the same 4-bit base, Kaggle 2×T4 ([report](section11-final-benchmark-2026-11-28.md)):

| Metric | Base | Fine-tuned |
|---|---|---|
| HumanEval pass@1 (greedy) | **0.884** [0.835, 0.927] | 0.573 [0.494, 0.653] |
| HumanEval pass@5 (5 samples) | 0.939 | 0.823 |
| MBPP pass@1 | **0.821** | 0.728 |
| Hallucination rate (HumanEval) | 0 % | 3.7 % |
| Generated test suites fully passing | 0.30 | **0.72** |
| Line coverage of generated tests | 91.7 % | 87.6 % |
| Vulnerability detection F1 | 0.625 (accuracy 0.50) | 0 (accuracy 0.49) |

The adapter improves the agent tasks it was trained on (test generation clearly) but **forgets general
coding ability** (−31 points HumanEval). The adapter is enabled for the four agents listed in §4.

A local review check used ten labelled diffs with the same prompt and model for both routes. The
base model flagged all six bugs, and V3 flagged none. Neither flagged any of the four safe changes.
This measures bug findings on small diffs. The reference overlap score in §4 measures similarity to
review comments. The base model still cited incorrect lines and sometimes suggested incorrect test
expectations. Forge checks line links against the diff and shows test suggestions for developer review.
The cases and runner are in [evaluate_review_local.py](../scripts/evaluate_review_local.py).

Local runtime on the demo laptop ([latency](../benchmarks/results/latency-final-20261125/README.md)):
TTFT 6.6 s (base) vs 7.2 s (LoRA), decode 4.8 vs 3.9 tokens/s, peak memory ≈ 7.8 GB, 15 warm runs
with 95 % intervals plus a cold run each.

End-to-end path through the real API — project, context, review, tests, fix refused without approval
and applied with it, re-test in Docker, CI plan, metrics, audit — verified on 26/11
([e2e](section13-e2e-2026-11-26.md)); it exposed and fixed a CRLF bug that blocked every model fix on
Windows files.

## 13. Ablation study (section 12)

| Comparison | Result |
|---|---|
| Base vs fine-tuned | agent tasks better, general coding worse (§4, §12) |
| FP16 vs INT8 vs INT4 | Q4 and Q8 equal on executable tasks, Q4 1.7× faster; FP16 infeasible on 16 GB (§5) |
| Standard vs optimized prompt | same accuracy (0.878 vs 0.884) with half the output tokens |
| Full vs reduced context | −31 % prompt tokens for −2.4 points pass@1 |
| Single vs multi-agent | team 1.7–5× slower, 3–4× prompt tokens, no measurable gain at n = 2 ([ablation](../benchmarks/results/ablation-single-vs-team-20261125/README.md)) |

## 14. Limitations

- Most quality numbers use 10–50 items per agent; small differences are not significant.
- Token-F1 measures overlap with a reference, not correctness; execution metrics are limited to
  HumanEval/MBPP and the Python tasks.
- Fine-tuning weakened one safety refusal; the guard is pattern-based.
- Everything runs on one CPU laptop; speed and memory numbers are specific to it.
- TestGenEval's code licence is non-commercial; two sources declare "other" licences.

## 15. Reproduce

Data: `datasets/<agent>/prepare-<agent>.ipynb`, code-analysis `build_from_primevul.py`. Training:
`datasets/train-qlora-unsloth.ipynb` (V3), `train-qlora.ipynb` (V2). Evaluation:
`eval-tuned.ipynb`, `eval-code-analysis.ipynb`, `final-benchmark.ipynb`,
`scripts/compare_tuned_eval.py`. Adapter to GGUF: §7 of the training report. Run Forge:
`scripts/start-forge.ps1 -LoraPath <forge-lora-v3-f16.gguf>`.
