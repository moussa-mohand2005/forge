# Training dataset for Forge

## Real data (new)

### Current preparation state (2026-10-13)

The current candidate is selected explicitly in `training/active-bundle.json`:
`datasets/training-overlap-screened-20261013/manifest.json`. It contains
459,713 records and is **not approved for training**. See the current
`docs/semantic-resolution-20261012/README.md`,
`docs/overlap-repair-20261013.md`, `docs/pre-finetuning-profile-overlap-20261013/`, and the CVE/runtime audit reports.
Older pilot files and `final-clean-2` are not the current candidate.

The previous 15,471 Code Analysis rows retain `training_ready=false` and pending
semantic review; the derived bundle has zero Code Analysis Train rows and keeps
3,545 held-out rows solely for pending source review. They must not enter the training selection as validated
vulnerability supervision. The user confirmed the original Colab database
and exporter are no longer available; do not auto-approve the cleaned export.
No archive or source flag was overwritten to implement that hold.

The downloaded upstream datasets and cleaned cloud-training pilot live in the git-ignored `real-data/` directory (provisioned locally, not shipped in this repository); see its own `README.md` and use that directory's JSONL files and source/license manifests for the real-data workflow. The root-level files described below are **synthetic format fixtures only**, not the real training corpus.

Before any full training run, prepare large archives with the streaming
token-budget gate:

```bash
python training/prepare_training_archives.py SOURCE.zip OUTPUT.zip \
  --tokenizer-path training/tokenizers/Qwen2.5-Coder-7B-Instruct \
  --max-tokens 2048
```

The command does not call a model. It preserves split boundaries, filters
over-budget rows, and refuses to overwrite an existing archive.

Validate the final manifest immediately before training:

```bash
python training/validate_training_gate.py datasets/training-overlap-screened-20261013/manifest.json
```

This lightweight gate checks declared token statistics and archive existence;
it does not scan every record, verify archive hashes, establish semantic
correctness, clear overlap, or authorize training. Full record verification is
performed separately by `verify_prepared_bundle.py` and independent reports.
License approval is checked only when the manifest policy requires it; the
current project policy explicitly does not make it a new training condition.
The API readiness endpoint additionally requires semantic approval and follows
the explicit active-bundle pointer, not the newest directory name.

This directory contains a small hand-curated SFT starter dataset. It is separate from `benchmarks/` so evaluation prompts and answers do not leak into training.

## Files

Current full-bundle preparation (separate from the starter files below):
`training_format.py` supplies hash-pinned offline assistant-only formatting;
`training_sampling.py` supplies Train-only hierarchical task/language weights.
The fixed initial policy is `sampling-plan-overlap-20261013.json`.
Evidence and limitations: `../docs/training-format-and-balance-20261013.md`;
full source cards: `../docs/dataset-cards-overlap-20261013.md`.
These utilities are not yet integrated into a GPU trainer and do not authorize training.

- `train.jsonl`: examples used to train the adapter.
- `validation.jsonl`: examples used during training to watch for overfitting. They are not in the Baseline benchmark.
- `dataset-card.md`: provenance, format, and limitations.

Each JSONL row uses the chat format:

```json
{"messages":[{"role":"system","content":"..."},{"role":"user","content":"..."},{"role":"assistant","content":"..."}]}
```

Validate before training:

```powershell
& '.\scripts\validate-training-dataset.ps1'
```

This starter set is intentionally small. It demonstrates the format and task coverage; it is not large enough to claim a useful fine-tuned model yet.
