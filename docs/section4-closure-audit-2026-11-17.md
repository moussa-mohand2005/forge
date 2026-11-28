# Section 4 — closure audit (2026-11-17, complete with resource limitation)

The authoritative scope is the ten current checkbox entries under section 4 of the Arabic checklist. The older plan references eight main requirements; the two added experimental progress entries do not remove any quantization requirement. The resource-qualified scope is met; no FP16 generation-quality or throughput result is claimed.

| Checklist entry | Evidence inspected | Assessment |
|---|---|---|
| Hardware and initial CPU measurements | `section4-20261022/hardware.json`, `native-baseline.json`, `continuation-smoke.json` | Recorded hardware and eight native rows; initial smoke only |
| Context and long-response development experiments | `context-f16/summary.json`, `long-f16-accounted/long-0.json` under that directory | Full/reduced outcomes preserved, including wrong answers; long answer independently recomputed exact 1..120 |
| FP16/INT8/INT4 on same checkpoint, resource limitations | Official pinned metadata and `section4-quant-20261116/artifact-verification-20261117.json` | Q4/Q8 verified and measured; FP16 hash verified, loaded, then stopped under recorded memory pressure before completing generation |
| Quality/time/memory/file size/throughput comparison | `section4-quantization-2026-11-17.md`, generation and native records, corrected `functional.json` | Q4/Q8 comparison verified; FP16 size/load/resident memory recorded, quality/throughput unavailable with measured reason; no general quality equivalence claimed |
| KV cache | `kv-k-comparison.json`, `context-q8k-quiet/`, prior performance report | Native and HTTP evidence recorded; allocation savings separate from total resident memory; no global speed claim |
| Flash Attention | `native-baseline.json` | Eight short CPU rows, 4/8 threads and on/off, two repeats; no long-context conclusion |
| Concurrency, queue, oversize rejection | `load-f16-accounted/`, `queue-f16-accounted/`, `accounting-audit.json` | Eight load and three queue requests rechecked complete with full usage; queue and rejected oversized request retained |
| Prompt/context with quality validation | `prompt-f16/`, `functional-f16/report.json`, `blind-review.json` | Four generated clamp candidates each raw14 passed; negative control retained; shorter review violates two-sentence constraint |
| Real model tool selection | `selection-f16/summary.json`, `telemetry-recovery.json` | All12 real decisions correct on these fixtures; shorter candidate not faster, no product instruction change |
| Long replies and continuation | `long-f16-accounted/long-0.json` | Exact120 lines, three rounds length/length/stop, complete usage; 372 output tokens, not evidence for >2048-token answers |

Paths without the common prefix in rows 2 and 5–10 are under `docs/section4-20261022/`. `section4-quant-20261116/prior-results-audit.json` records seven fresh checks on the raw evidence; `earlier-evidence-inventory.json` records hashes of the earlier files. Neither inventory nor narrow checks substitute for the stated scope limits.

Recent verification: 43 targeted tests passed, including 10 new quantization failure-path tests. Corrected Docker evaluation ran both Q4/Q8 and produced eight explicit passing outcomes each, with generation-to-source binding and source hashes. Previous raw summaries are retained. No full backend-suite or final scientific benchmark claim is made.

Closure: FP16 attempt is terminal (exit1, generation_complete=false), artifact hash verified, observed resource cutoff recorded. The two quantization entries now accurately state measured Q4/Q8 trade-offs and FP16 limitations permitted by the resource-qualified requirement. No FP16 solution exists to evaluate; not-evaluated is not a failure score. No claim of a successful three-format quality benchmark is made. Native FP16 benchmark was not attempted after the resource cutoff. Historical reports are superseded by the November17 comparison. No model server from this task remains; Docker was stopped before FP16. No unrelated changes were committed, reverted, or cleaned.
