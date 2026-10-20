# Training preflight - 2026-10-12

Final update: the original candidate checkpoint below is historical. Local
filtering and complete structural/token verification have now finished for
all eight archives. The new output gate is `ready: true`, with no errors.
See `training-filtering-2026-10-12.md` and
`../datasets/training-ready-20261012/gate-validation.json`.
This does not approve semantic quality or start training.

## Verified local checkpoint

Command: `python training/validate_training_gate.py datasets/final-clean-2/manifest.json`

Result: `ready: false`. All eight archive files are present. The gate reports
only token-budget violations for six datasets; it does not require license
approval under the current policy. This gate reads manifest metadata and paths;
it is not a new full-content or semantic audit of the archives.

| Dataset | Records in candidate manifest | Recorded over 2,048 tokens | Recorded maximum |
|---|---:|---:|---:|
| code-analysis | 15,554 | 0 | 2,048 |
| code-review-code-refinement | 149,398 | 82,139 | 33,445 |
| code-review-comment-generation | 106,950 | 60,442 | 35,378 |
| code-review-diff-quality | 185,221 | 118,622 | 35,924 |
| debugging | 2,416 | 1,569 | 820,224 |
| devops | 12,606 | 0 | 358 |
| documentation | 70,712 | 257 | 6,714 |
| test-generation | 377,788 | 1,423 | 19,500 |

These are existing candidate-manifest counts, not newly recounted training
template lengths. Actual accepted counts can change after recounting.

## Preparation issue identified

The preparer previously accepted cached token counts even when explicitly
provided a tokenizer. This could retain over-budget records or reject valid
records when cached counts used a different template. A regression test covers
both directions. An explicit tokenizer must be authoritative.

The sequential wrapper returns preparation statistics, not a complete
gate-compatible output manifest. Do not feed those statistics to the final
gate as if they were an approved manifest.

## Real tokenizer probe (bounded, not a full audit)

Recounted the first training row in each final archive with the local Qwen
tokenizer and its actual chat template through the preparation code:

| Dataset | Chat-template tokens | Cached record count |
|---|---:|---:|
| code-analysis | 353 | 353 |
| code-review-code-refinement | 3,130 | absent |
| code-review-comment-generation | 848 | absent |
| code-review-diff-quality | 5,546 | absent |
| debugging | 1,284 | absent |
| devops | 86 | absent |
| documentation | 489 | absent |
| test-generation | 4,799 | absent |

This proves the tokenizer can process actual archive records and confirms the
need for filtering. Eight rows cannot establish full-corpus token accuracy,
semantic quality, contamination safety, or training readiness.

## Baseline loader repair

The model-free benchmark previously referenced an absent legacy Methods2Test
archive. Its code-analysis branch also selected the first JSONL member rather
than requiring a held-out split. The loader now uses the eight final candidate
archives and reads only test.jsonl for every agent. A regression fixture puts
train.jsonl first and verifies it cannot enter evaluation.

The new model-free request-validation report is
../benchmarks/results/preflight-requests-20261012.json. This is not a scored
model baseline. Historical reports are preserved but are not proof of a
quality-scored baseline on the newly fixed held-out loading path; rerun that
baseline after freezing the final training/evaluation configuration.

## Hardware and next handoff

- Local free disk measured at approximately 12.83 GiB before preparation.
- Windows reports Intel UHD Graphics 620; no NVIDIA controller was reported.
- At the original preflight checkpoint, full preparation had not started.
  Following the user's request, local recount/filtering has completed into
  `datasets/training-ready-20261012`, without modifying the candidate archives.
  See that directory's `preparation-report.json` for all eight archives, actual
  retained/rejected counts, and the final `token_budget_verified` status.
- GPU training has not started. Colab/Kaggle remains an option for training;
  local data filtering does not require a GPU.
- Transfer the updated preparation scripts and Qwen tokenizer with the data.
  Keep source archives unchanged and use a fresh output directory.
- Preserve preparation statistics, verify the new archive contents and splits,
  create a manifest pointing at the prepared archives, then run the final gate.
- Semantic review, cross-source contamination review, sampling balance and a
  quality-scored baseline remain open. This checkpoint does not approve training.
