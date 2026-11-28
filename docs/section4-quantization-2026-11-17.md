# Section 4 — quantization comparison (resource-bounded conclusion, 2026-11-17)

Section 4 measurements are complete within the checklist resource allowance: Q4/Q8 measured; FP16 loaded but generation aborted under observed memory pressure. FP16 quality and throughput remain unavailable.

## Verified artifacts

`section4-quant-20261116/artifact-verification-20261117.json` records fresh SHA256 checks: local Q4_K_M and Q8_0 both match the official Qwen/Qwen2.5-Coder-7B-Instruct-GGUF revision `13fb94bfda8c8cf22497dc57b78f391a9acb426a`. These are publisher quantizations of the same base model, not re-quantizations of Q4. Q4_K_M is mixed K-quant, not uniform integer-4 storage.

## Existing generation experiment, newly evaluated

Eight fixed Python development tasks, one generation per task and format; temperature 0, seed 17, maximum 400 output tokens, CPU 8 threads, context 4096, one slot, llama.cpp b10999. All 16 responses ended with `stop`. Unit-test bodies were not included in model prompts. Fresh Docker evaluation on 2026-11-17 returned exit 0 and raw pytest `8 passed` for each model. See `section4-quant-20261116/functional.json` and the saved generation records and solutions.

| Metric | Q4_K_M | Q8_0 |
|---|---:|---:|
| Actual model file bytes | 4,683,073,536 | 8,098,525,184 |
| Development tasks passing | 8/8 | 8/8 |
| Mean per-request decode tokens/s | 4.446 | 3.272 |
| Mean per-request prompt tokens/s | 13.360 | 9.932 |
| Total request wall time, seconds | 153.1 | 173.6 |
| Observed load time, seconds | 16.8 | 10.7 |
| Sampled peak process working set, bytes | 7,654,010,880 | 7,859,818,496 |

These are unweighted means of request rates, not aggregate throughput. Output lengths differ. Working set is Windows resident process memory, not committed memory, total system memory, or file size; mmap/paging and the OS affect it. Load times are not controlled cold-cache measurements. Request timings may reuse a common prompt prefix (the runner did not explicitly disable prompt caching). There is no TTFT measurement in this non-streaming experiment. One pass per task and eight simple tasks cannot establish quality equivalence or general accuracy.

## Native throughput cross-check

`section4-quant-20261116/llama-bench.json`: CPU, 8 threads, two samples per row, prompt-only 64 tokens or decode-only 32 tokens. Reported mean ± sample standard deviation:

| Metric, tokens/s | Q4_K_M | Q8_0 |
|---|---:|---:|
| Prompt processing | 17.0169 ± 0.0889 | 10.0020 ± 0.1778 |
| Decode | 5.5722 ± 0.0328 | 3.2724 ± 0.0453 |

Short native microbenchmarks are not end-to-end latency or quality measurements. They support faster Q4 throughput on this machine for these workloads, not a universal speed claim. Product defaults have not changed.

## FP16 measured resource limitation

The official 15,237,853,184-byte FP16 artifact was downloaded and its SHA256 verified against the same pinned revision (`fp16-artifact-verification.json`). Docker was stopped before inference. The identical server settings were used: CPU eight threads, one slot, context4096. The server loaded successfully (server log45.47s, harness readiness47.6s). Thus FP16 is not categorically impossible on this architecture.

The first clamp request remained incomplete for216.13s. Two observations117s apart found only100,122,624 and200,433,664 bytes available system RAM. The experiment was deliberately stopped after263.56s process lifetime to release pressure without closing user applications. This was an operator resource cutoff, not a model crash, automatic OOM or the900s HTTP timeout. See `fp16/resource-samples.jsonl`, `runtime-observation.json`, `resource-abort.json`, `server.log`, and `generation.json`.

The sampled peak resident working set was12,840,411,136 bytes; after load it was12,231,958,528 bytes. The generation runner exited1 with `generation_complete=false` and null throughput. The remaining seven connection failures occurred after termination and are not seven independent model failures. No completed FP16 source was available for functional evaluation: quality is **not evaluated**, not0/8; prompt/decode rates and full workload latency are **unavailable**. The recorded230.5s sums the interrupted request and subsequent failed connection attempts, not a comparable successful workload time. No native FP16 speed is inferred.

A machine with more available RAM is needed to finish this FP16 comparison under a comfortable resource envelope; no exact minimum or universal impossibility is established. The checklist expressly permits documenting resource-constrained settings. The Q4/Q8 comparison covers quality, request time, resident memory, actual file size and throughput; FP16 contributes verified artifact size, successful load, sampled memory and the measured incomplete-run limitation.

## Measurement runner review fixes (2026-11-17)

Independent review identified three failure paths: absent test outcomes could be counted as passes, stale source files could survive failed reruns, and partial/truncated generation could return success. The runner now refuses an existing solutions directory for new generation; requires all eight unique tasks with `stop` and valid finite speed fields; verifies every evaluated source against the saved response; records source hashes; and requires explicit verbose pytest outcomes. Missing outcomes are unexecuted, and incomplete evaluation returns nonzero. These outcome lines are parser evidence, not a security boundary against deliberately adversarial Python output.

Ten focused regression cases failed before the helper implementation and then passed. The expanded related group passed 43 tests. A fresh Docker run with the corrected evaluator again produced 8/8 for each Q4/Q8 with complete explicit outcomes and source hashes in `functional.json`. The old summary is preserved as `functional-legacy.json`. FP16 resource limitation is documented above; it does not supply a quality or throughput result.
