# Section 2 — Qwen2.5-Coder-7B vs Phi-4-mini (base models, local CPU, 23–24/11/2026)

Raw evidence: `docs/section2-qwen-phi-20261123/` (every answer with finish reason and timings,
per-model `report.json`, Python-task generations, Docker results in `python-tasks/functional.json`).
Runner: `scripts/run_qwen_phi_comparison.sh` → `scripts/compare_models_agents.py` and
`scripts/measure_quantization.py`.

## Models

| | Qwen2.5-Coder-7B-Instruct | Phi-4-mini-instruct |
|---|---|---|
| Size | 7.6 B | 3.8 B |
| File | `qwen2.5-coder-7b-instruct-q4_k_m.gguf` (official Qwen GGUF, 4.68 GB) | `Phi-4-mini-instruct-Q4_K_M.gguf` (unsloth/Phi-4-mini-instruct-GGUF @ `78eb92a4`, 2.49 GB, SHA-256 `88c00229…`, matches the HF LFS hash) |
| Licence | Apache-2.0 | MIT |
| Runtime | llama.cpp b10999 `llama-server`, CPU, 8 threads, context 4096, one model in memory at a time | same |

Microsoft publishes no official GGUF for Phi-4-mini; the Unsloth conversion is used and pinned.

## Protocol (same for both models)

- **Agent tasks:** the first 10 items of each agent's seeded test sample (a subset of the baseline's
  50), dataset system + user prompt, temperature 0, seed 17, **256 output tokens**. All answers are
  kept, including truncated ones; no request failed or timed out.
- **Executable check:** the 8 fixed Python tasks of section 4 with hidden unit tests, run in the
  Docker sandbox (no network), 400 output tokens.

## Results

| Agent (n = 10) | Qwen token-F1 | Phi token-F1 | Qwen truncated | Phi truncated | Qwen s/answer | Phi s/answer |
|---|---|---|---|---|---|---|
| debugging | 0.088 | 0.074 | 9 | 7 | 97.6 | 56.4 |
| code-review | 0.059 | 0.053 | 6 | 5 | 67.5 | 39.8 |
| code-analysis | 0.088 | 0.077 | 7 | 10 | 97.0 | 54.7 |
| test-generation | 0.166 | 0.081 | 10 | 8 | 124.9 | 61.4 |
| documentation | 0.161 | 0.137 | 8 | 10 | 73.9 | 37.5 |
| devops | 0.216 | 0.183 | 1 | 0 | 13.3 | 8.3 |

| Other checks | Qwen | Phi |
|---|---|---|
| Python tasks passing hidden tests (Docker) | 8 / 8 | 8 / 8 |
| code-analysis: vulnerable flagged / safe flagged (5 + 5) | 3 / 4 | 5 / 5 (flags everything) |
| devops: `bash -n` OK / same main command | 9 / 2 | 8 / 2 |
| Decode speed, Python tasks (tokens/s) | 5.5 | 9.5 |
| Prompt speed (tokens/s) | 16.4 | 27.5 |
| Load time (s) | 12.9 | 6.9 |
| Peak resident memory (GB) | 7.9 | 4.5 |

## Reading

- **Quality:** Qwen is ahead on every agent's reference overlap (largest gap on test-generation,
  0.166 vs 0.081); on the easy Python tasks both pass 8/8, so they do not separate the models.
- **Cost:** Phi is ~1.7–2× faster and needs ~43 % less memory on this machine.
- **Both base models** write long explanations: 41/60 (Qwen) and 40/60 (Phi) answers hit the
  256-token budget, which also explains why no base answer is a complete diff or valid test file.
  This is the behaviour fine-tuning fixed for Qwen (section 3: diff 50/50, valid Python 41/50).
- **Choice:** Qwen stays the project model (better quality, code-specialised, already fine-tuned);
  Phi-4-mini is the documented fallback for machines with < 8 GB free RAM.

## Limits

n = 10 per agent and one sample per item: differences of a few F1 points are not significant.
Token-F1 measures overlap with the reference, not correctness. Same token budget for both models,
which penalises verbosity equally. Phi was not fine-tuned.
