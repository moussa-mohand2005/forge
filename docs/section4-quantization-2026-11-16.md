> Final update 2026-11-17: section4 closed within its resource allowance. See [current comparison](section4-quantization-2026-11-17.md) and [closure audit](section4-closure-audit-2026-11-17.md). Earlier pending/storage statements below are historical. FP16 was downloaded, hash-verified and loaded; generation was stopped under recorded memory pressure, so its quality/throughput remain unmeasured.

# Section 4 — quantization levels of the same model (2026-11-16)

**Status update (2026-11-17):** This earlier report is superseded by [the current comparison](section4-quantization-2026-11-17.md). FP16 is now being downloaded after available disk space increased; it has not yet been measured.

**Scope:** checklist section 4, the two quantization items. Same checkpoint
(Qwen2.5-Coder-7B-Instruct), the official Qwen GGUF files, on this laptop
(Intel i5-8350U, 4 cores / 8 threads, 17 GB RAM, CPU only, llama.cpp b10999).

| level | file | size | SHA-256 matches Hugging Face |
|-------|------|------|------------------------------|
| INT4 (Q4_K_M) | `qwen2.5-coder-7b-instruct-q4_k_m.gguf` | 4.68 GB | yes (checked 2026-10-22) |
| INT8 (Q8_0) | `qwen2.5-coder-7b-instruct-q8_0.gguf` | 8.10 GB | yes (`b36a4e1c…f685f`, downloaded 2026-11-16) |
| FP16 | `qwen2.5-coder-7b-instruct-fp16.gguf` | 15.24 GB | not downloaded — see below |

Reproduce:

```bash
python scripts/measure_quantization.py generate --model <file.gguf> --label <level> --out docs/section4-quant-<date>
python scripts/measure_quantization.py evaluate --out docs/section4-quant-<date>
llama-bench -m <q4.gguf> -m <q8.gguf> -p 64 -n 32 -t 8 -r 2 -o json
```

Raw files: `docs/section4-quant-20261116/` (per-level `generation.json`, the
generated `solutions/`, `functional.json`, `llama-bench.json`).

## Results

| | INT4 (Q4_K_M) | INT8 (Q8_0) |
|---|---|---|
| model size on disk | **4.68 GB** | 8.10 GB |
| llama-bench prompt speed (64 tokens, 2 runs) | **17.02 ± 0.09 tok/s** | 10.00 ± 0.18 tok/s |
| llama-bench generation speed (32 tokens, 2 runs) | **5.57 ± 0.03 tok/s** | 3.27 ± 0.05 tok/s |
| server: mean generation speed over 8 tasks | **4.45 tok/s** | 3.27 tok/s |
| server: total time for the 8 tasks | **153.1 s** | 173.6 s |
| server: load time | 16.8 s | 10.7 s (file partly cached after download) |
| peak working set (llama-server) | 7.65 GB | 7.86 GB |
| functional pass rate (hidden tests, Docker) | **8 / 8** | **8 / 8** |
| identical solutions between levels | 5 of 8 | |

**Quality.** Eight small Python tasks, one sample each at temperature 0; the
model never saw the tests. Every solution from both levels passed its hidden
unit tests inside the Docker sandbox. Three of the eight solutions differ in
text between INT4 and INT8 but behave the same on these tests. This set is too
small and too easy to show a quality difference: it shows that INT4 did not
lose correctness here, not that the two levels are equal in general.

**Speed.** The short native benchmark measured approximately 1.7× higher throughput for Q4; the unweighted mean server decode rates differ by approximately 1.36×. Memory bandwidth is a possible explanation, but these experiments did not measure bandwidth or establish causality.

**Memory.** Sampled peak working sets were 7.65 and 7.86 GB. These are resident process measurements affected by mmap and Windows paging, not total memory demand. No page-fault or disk-I/O measurements were saved, so the cause of the similar peaks is not established. File size is a separate storage metric, not a substitute for measured RAM usage.

## FP16 — pending measured feasibility

FP16 requires a 15,237,853,184-byte artifact. The earlier claim of absolute infeasibility was not established by a load attempt. Available RAM is constrained, but the current disk inventory permits downloading the official artifact. A bounded load/generation attempt and resource observations remain pending. No FP16 speed or quality result is claimed.

## Recommendation

Keep **Q4_K_M** as the default local model: the same pass rate on these tasks,
about 1.7× the native microbenchmark throughput (1.36× mean server decode rate), and 58% of the file size. Re-run the same harness on the
fine-tuned model once it is converted to GGUF, and with a larger task set before
claiming a quality difference between levels.
