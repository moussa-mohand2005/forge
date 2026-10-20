# Baseline evaluation

`baseline_tasks.json` is the fixed task set used before Fine-tuning. It covers explanation, bug detection, test generation, code understanding, and a false-positive check.

Run a safe preview without calling Qwen:

```powershell
& '.\scripts\run-baseline.ps1' -WhatIf
```

When Qwen and the Forge API are running, execute the real baseline:

```powershell
& '.\scripts\run-baseline.ps1'
```

Each run writes a timestamped JSON report under `benchmarks/results/`. `duration_ms` measures the API round trip, not generation-only speed or TTFT. Successful HTTP responses include the effective request/source snapshot and its UTF-8 SHA256 so the input can be reproduced.

Evaluator v2 no longer treats matching keywords as correctness. `missing_signals` remains diagnostic only:

- `fail`: invalid output contract, JSON masquerading as test code, or a contradicted explicit fixture rubric.
- `review`: structurally accepted output still needs semantic review or sandbox execution. Matching bug lines does not establish a correct diagnosis.
- `pass`: currently restricted to an explicit known-clean fixture returning no findings. It is not proof of general bug detection performance.
- `error`: transport or evaluator failure.

Old reports are historical and unchanged. In particular, the v1 report containing five `pass` flags includes a truncated test payload; it must not be reported as 100% model correctness. Generated artifacts and benchmark questions must remain outside training. Executable test scoring, context budgeting, frozen evaluation datasets and live-model remeasurement are still pending.

## Comparing baseline and post-training reports

After running the same held-out benchmark against two model versions, compare
the JSON reports without making new model calls:

```powershell
python -m backend.compare_benchmarks `
  backend/benchmark-baseline-final.json `
  backend/benchmark-post-finetune.json `
  --output benchmarks/results/benchmark-comparison.json
```

The comparison reports per-agent deltas for successful responses, truncation,
non-empty rate, task-signal score, lexical overlap, and latency. A positive
task-signal delta is labelled `improved`; this remains a deterministic
regression signal, not proof of semantic correctness.
