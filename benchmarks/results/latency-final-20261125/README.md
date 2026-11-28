# Latency, TTFT and throughput — final local setup, base vs fine-tuned (25/11/2026)

`scripts/measure_latency_final.py` → `report.json` (every request), `server-*.log`.
llama-server b10999, CPU 8 threads, context 4096, Q4_K_M base + V3 LoRA GGUF loaded; adapter chosen
per request (scale 0 = base, 1 = fine-tuned) as Forge does. 5 prompts (shortest seeded test item of
debugging, code-review, test-generation, documentation, devops; 96–… tokens), streaming, temperature 0,
seed 17, exactly 128 output tokens (`ignore_eos`), no prompt cache. Fresh server per configuration:
1 cold request, then 3 warm rounds × 5 prompts. 0 failed requests, 0 server restarts.

| Metric (warm, n = 15, mean [95 % CI]) | Base | Fine-tuned (LoRA) |
|---|---|---|
| TTFT (s) | 6.64 [5.09, 8.19] | 7.23 [5.43, 9.03] |
| Total time for 128 tokens (s) | 33.2 | 40.3 |
| Decode (tokens/s) | **4.78 [4.69, 4.88]** | **3.91 [3.63, 4.20]** |
| Prefill (tokens/s) | 14.0 [13.0, 15.1] | 13.0 [12.1, 13.8] |
| Cold request TTFT (s) | 7.72 | 6.55 |
| Server ready after start (s) | 10.2 | 12.6 |
| Peak resident memory (GB) | 7.89 | 7.68 |

Reading: applying the LoRA costs ≈ 18 % decode speed on this CPU (llama.cpp keeps the adapter
tensors on the plain CPU buffer, see the `cannot use buft 'CPU_REPACK'` warnings) and ≈ 7 % prefill;
TTFT intervals overlap, memory is unchanged. Caveat: the fine-tuned configuration ran second and its
last round was slower (decode 4.25 → 4.17 → 3.32 tok/s by round), which suggests thermal throttling,
so part of the gap may be order effect. Energy and cost were not measured (no power meter).
