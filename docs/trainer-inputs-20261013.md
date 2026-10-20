# Trainer input integration — 2026-10-13

Prepared, not training approved. No fine-tuning, model loading or forward/backward pass occurred.

## Actual prepared store

`datasets/training-input-store-20261013/` contains a read-only-consumed SQLite store of **356,672 Train** and **42,347 eligible Validation** rows. The other 2,171 Validation rows are pending Code Analysis and remain unchanged in the source bundle, excluded from loss. **No Test payload was read into this store**. Full source archives stay intact.

Source manifest SHA256: `aa924c323632bdd3265b62263515618c3c60678f9829a69d46771f86ecca4392`.
SQLite SHA256: `c0577b3a8a70224496deda56dec697de53dc9206e14c4bc5681ff17a284f12c3`.
SQLite size: 1,436,266,496 bytes. The store's `store.json` and `sampling-plan.json` record its provenance. Sampling-plan hash uses canonical JSON, not the on-disk pretty-printed file bytes.

Build command (use a NEW output path; existing output is refused):

```powershell
python -m training.training_input_store --manifest datasets/training-overlap-screened-20261013/manifest.json --sampling-plan training/sampling-plan-overlap-20261013.json --output datasets/training-input-store-20261013
```

The builder snapshots one ZIP at a time and hashes the snapshot before parsing, checks exact member inventory, Train/Validation split counts, eligibility, exact Train language bucket counts and task weight sums. It verifies source hashes and the manifest again before atomic directory publication. Test member names are checked, but Test payloads are not parsed. Failure leaves the final output absent. Pending Train fails; pending Validation is omitted explicitly.

`StoredDataset` checks the complete database digest before opening and uses lazy Qwen assistant-only formatting, with cached count/budget enforcement on every retrieval. Each worker uses its own read-only SQLite connection; no full source JSON corpus or token IDs need live in RAM. Weight vectors are retained in RAM. Hashing the 1.4GB database on each dataset construction is an intentional integrity/startup tradeoff; protect the verified local store against concurrent modification during use.

## Trainer data hooks

`training/store_trainer.py` exposes `StoreTrainerMixin` for `class BoundTrainer(StoreTrainerMixin, transformers.Trainer)`. It overrides the inspected local Transformers 4.57.3 `_get_train_sampler(train_dataset=None)` and `_get_eval_sampler(eval_dataset)` hooks. Epoch samplers use replacement and seed + epoch; Validation stays sequential and unweighted. The mixin refuses Test for checkpoint evaluation and refuses multi-device/distributed training, which has not been validated.

Supply `StoredDataset(..., 'train', pinned_tokenizer)` and `StoredDataset(..., 'validation', pinned_tokenizer)` plus `partial(collate_examples, pad_token_id=pinned_tokenizer.pad_token_id)` to that trainer. The tokenizer must be loaded through `load_pinned_tokenizer` with `sampling-plan.json`'s tokenizer file hashes. This file intentionally contains no `.train()` invocation: data-hook integration is not training authorization or a finished GPU recipe.

CPU data-loader smoke used actual store rows: four two-example weighted Train batches and four two-example natural Validation batches. All input/attention/label dimensions matched, sequences stayed below 2,048, padding labels were masked. Details: `docs/trainer-input-smoke-20261013.json`. This tests 16 example retrievals, not full new retokenization.

## Remaining runtime work

Local imports found `accelerate` and `peft` unavailable. No real Hugging Face Trainer was instantiated; source-level hook compatibility and standalone Torch loader/sampler behavior were checked. Epoch forwarding through the real Accelerator/Trainer, resume and memory behavior must be exercised on the final pinned GPU environment. No packages were installed. No HF weight checkpoint identity was established by the local tokenizer revision or GGUF digest.

Need the actual Kaggle `kaggle-preflight-report.json`, GPU-compatible pinned dependencies and checkpoint weights, bounded model-load/memory test, final hyperparameters and a real pre-training Qwen/Phi baseline. Corpus semantic readiness remains false. No training begins based only on this prepared store.
