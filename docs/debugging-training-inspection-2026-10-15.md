# Debugging training artifact inspection — 2026-10-15

Artifact: `forge-debugging-final.zip` (826,194,913 bytes).
SHA256: `72a7cb8ad766b361a65c6f5204fc757fa9c5b47042a121aed3e00b89ce889930`.

Read-only ZIP inspection: 68 entries, no duplicate/unsafe member paths, complete ZIP CRC check passed. All inventoried SHA256 checks for checkpoints 30, 40 and 48 passed, including optimizer, scheduler, FP16 scaler, both ranks' RNG, adapter and Trainer state. The binding matches configuration. Encoded inputs match recorded hashes and counts (756 Train, 31 Validation). No pickle deserialization, model loading, generation or training was performed locally.

Reports show successful completion after resuming checkpoint-1: returncode 0, global_step 48/48, epoch 1.0, watchdog not fired. Both rank reports identify Tesla T4/world_size 2. Reported resumed-run runtime: 2,798.145 seconds (46m38s), not total wall-clock including failed attempt/setup. Reported Train Loss: 0.8223485152; resumed aggregate need not equal a fresh uninterrupted epoch average.

| Step | Validation Loss |
| --- | --- |
| Before training | 0.8890900016 |
| 10 | 0.8012817502 |
| 20 | 0.7919016480 |
| 30 | 0.7848549485 |
| 40 | 0.7820143700 |
| 48 | 0.7814347148 |

Relative Validation Loss decrease: 12.10848%, NOT an accuracy increase. Validation improves at each recorded interval, with diminishing gains near the end. This does not establish absence of overfitting or semantic debugging improvement; Validation has only 31 examples. Test is reported unused.

Best checkpoint: 48. `best-adapter/adapter_model.safetensors` matches checkpoint-48 byte-for-byte (SHA256 `8acfc58a7d8b7a08e091360f2710a77c05cab28e247101196775ee7b3bedddee`). LoRA r=16, alpha=32, dropout=.05, seven attention/MLP targets, 40,370,176 trainable parameters. Export is an adapter, NOT a standalone merged model. Adapter config references the old Kaggle `/tmp` base-model path: evaluation must load the pinned public base model explicitly, then attach the adapter.

GPU report peaks: allocated 13.029/13.033 GiB; reserved 14.160/14.025 GiB. These are PyTorch peaks, not a guarantee of future fit or comprehensive external GPU allocations. Recovery recorded expandable_segments:True without changing training configuration. Live-session checkpoint resume succeeded; persistence/recovery from a new Kaggle saved-version session is not established by this archive alone.

Decision: retain epoch-one adapter and run matched base-versus-adapter Debugging benchmark before deciding on another epoch. No accuracy/pass rate has yet been measured for this trained adapter. No additional training or benchmark run authorized/executed during this inspection.
