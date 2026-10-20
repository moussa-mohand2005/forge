# Local token-budget filtering — 2026-10-12

Status: TOKEN BUDGET VERIFIED. All eight archives completed and verified.
This is not approval of semantic quality or a completed training run.

## Processing policy

- Sources: `datasets/final-clean-2/*-final.zip`, preserved unchanged.
- Outputs: `datasets/training-ready-20261012` (new archives, no source overwrite).
- Local tokenizer: `training/tokenizers/Qwen2.5-Coder-7B-Instruct`.
- Every source conversation is recounted with
  `apply_chat_template(tokenize=True, add_generation_prompt=False)`.
- Drop whole records above 2,048 tokens; do not truncate or move retained
  records between train, validation and test.
- Preserve the existing license policy. No training or paid service is started.

## Observed results

| Dataset | Source records processed | Retained | Dropped above budget |
|---|---:|---:|---:|
| code-analysis | 15,554 | 15,554 | 0 |
| debugging | 2,416 | 847 | 1,569 |
| devops | 12,606 | 12,606 | 0 |
| documentation | 70,712 | 70,455 | 257 |
| test-generation | 377,788 | 376,365 | 1,423 |
| code-review-comment-generation | 106,950 | 46,508 | 60,442 |
| code-review-code-refinement | 149,398 | 67,259 | 82,139 |
| code-review-diff-quality | 185,221 | 66,599 | 118,622 |
| **Total** | **920,645** | **656,193** | **264,452** |

Final full-content verification: **656,193 retained records verified**, with
zero missing token counts and zero records above 2,048 tokens. The original
candidate manifest and source archives are unchanged. Final preparation
statistics are saved in `datasets/training-ready-20261012/preparation-report.json`.
The new manifest and `gate-validation.json` are in the same output directory.
The gate returned `ready: true`, `errors: []` for all eight datasets.

## Verification

The verifier reads every retained record, checks ZIP CRC through full member
reads, schema, record IDs, declared/member split agreement, full fresh token
count coverage and bounds, exact-input separation between splits inside each
archive, and output SHA256. It does not retokenize a second time: the counts
being checked were computed afresh by the preparer.

Commands executed successfully (exit code 0):

```powershell
.venv-pipelines/Scripts/python.exe -X utf8 training/verify_prepared_bundle.py datasets/final-clean-2/manifest.json datasets/training-ready-20261012
.venv-pipelines/Scripts/python.exe -X utf8 training/validate_training_gate.py datasets/training-ready-20261012/manifest.json
```

The output manifest uses portable archive paths and SHA256 hashes. Its status
is deliberately scoped to structural/token verification. The gate's `ready`
field covers the configured gate conditions only, not semantic quality.
Manifest SHA256: `36887baebc5b3e7c9bacaf691d3d61f88d6ee11db40afca6dabf43518599be1e`.
The verifier CLI refuses to overwrite an existing manifest. For a later
recheck without publishing, call `verify_bundle()` with the original candidate
and the output directory, then run the gate on the saved manifest.

The previous two workers were interrupted before producing final archives.
Their explicitly identified newline-committed temporary outputs are reused
only after checking record contents and order against the unchanged sources.
The uncommitted tail of each split is freshly recounted. Existing counts in
arbitrary source datasets are still not trusted. Recovery files are preserved.
See `training/recover_preparation.py` and the output directory's recovery logs.

Seven verifier tests and seven recovery tests passed; the complete backend suite
passed with **267 tests**. Recovery review also confirmed scalar and batched
counts match using the installed local Qwen tokenizer. A stats-file collision
is now refused before processing, and regression tests cover full/partial
batches, independent split tails and fresh overbudget rejection.
Semantic correctness, near-duplicates across sources, benchmark
contamination, sampling balance, final training-template configuration and a
quality-scored baseline remain separate checklist items.
