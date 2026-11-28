# Section 3 — Fine-tuning Qwen2.5-Coder-7B for the six Forge agents (21–23/11/2026)

Evidence folder: `docs/section3-training-20261123/` (training reports with full loss history,
eval predictions, artifact hashes in `artifacts.json`, paired comparison `v3-vs-baseline.json`).

## 1. Setup

| | Value |
|---|---|
| Base model | `Qwen/Qwen2.5-Coder-7B-Instruct` (V3 loads the identical weights from `unsloth/Qwen2.5-Coder-7B-Instruct`) |
| Method | QLoRA: 4-bit NF4 base (double quant, fp16 compute), LoRA r=16, alpha=32, on q/k/v/o/gate/up/down |
| Why QLoRA | a 7B model only fits a 16 GB T4 for training when the frozen base is 4-bit; LoRA trains 40.4 M of 7.66 B parameters (0.53 %) |
| Loss | assistant answer only (system + user tokens masked with -100) |
| Length rule | records over 1,024 tokens are **dropped, never truncated** (the dataset itself keeps ≤ 2,048) |
| Optimisation | lr 2e-4, cosine, warmup 3 %, 1 epoch, effective batch 16, seed 20261107 |
| Selection | eval every 100 (V2) / 200 (V3) steps on 200 validation examples; best `eval_loss` checkpoint kept (`load_best_model_at_end`); the test split is never used during training |
| Hardware | Kaggle, 2× Tesla T4 (no native bf16 → fp16) |

Notebooks: `datasets/train-qlora.ipynb` (V2, HF Trainer + PEFT + bitsandbytes, DDP on 2 GPUs with
`torchrun`), `datasets/train-qlora-unsloth.ipynb` (V3, Unsloth `FastLanguageModel` +
`use_gradient_checkpointing="unsloth"`, 1 GPU), `datasets/eval-tuned.ipynb`,
`datasets/eval-code-analysis.ipynb`. Comparison script: `scripts/compare_tuned_eval.py`.

### Runs that did not count
- V0 (single GPU, Draft): `torch.cuda.is_bf16_supported()` is True on a T4 through emulation, so
  training ran in emulated bf16 at ~236 s/step (ETA 128 h). Fixed by using bf16 only when the compute
  capability is ≥ 8.
- V1 (single GPU, fp16, all 59,312 examples): >100 s/step, would need ~100 h; cancelled. Led to the
  per-agent cap and to DDP on both GPUs.

## 2. Data actually trained on (kept after the 1,024-token filter)

| Agent | V2 | V3 | Source |
|---|---|---|---|
| debugging | 437 | 437 | SWE-Gym |
| code-review | 6,000 | 6,000 | github-codereview |
| code-analysis | 6,000 (old build) | 3,634 (rebuilt) | PrimeVul |
| test-generation | 360 | 360 | TestGenEval |
| documentation | 4,701 | 4,701 | CodeSearchNet (python) |
| devops | 6,000 | 6,000 | NL2SH-ALFA |
| **Total** | **23,498** (1,469 steps) | **21,132** (1,321 steps) | |

The only data difference between V2 and V3 is code-analysis (section 4).

## 3. Training results

| | V2 — HF + DDP | V3 — Unsloth |
|---|---|---|
| GPUs | 2× T4 | 1× T4 |
| Steps | 1,469 / 1,469 | 1,321 / 1,321 |
| Train runtime | 21,432 s (5.95 h) | 21,414 s (5.95 h) |
| s / step | 14.6 | 16.2 |
| Throughput per GPU | 0.55 examples/s | 0.99 examples/s (**≈ 1.8×**) |
| Final train loss (epoch mean) | 1.095 | 1.104 |
| Eval loss, first → best | 1.462 (step 100) → **1.409** (step 1,469) | 1.520 (step 200) → **1.461** (step 1,200) |
| grad_norm range | 0.34 – 1.08 | 0.34 – 1.23 |
| Selected checkpoint | checkpoint-1469 | checkpoint-1200 (last eval; the last 121 steps ran at ~0 lr) |
| Adapter SHA-256 (`adapter_model.safetensors`) | `da470ee1b3fbf524…` | `4b1acfe29fb58a0a…` |

Both runs: eval loss decreased at every evaluation (no overfitting signal), training stable.
V2 and V3 eval losses are **not comparable**: the validation sample changed with the code-analysis
rebuild (longer, harder answers). Peak VRAM was not measured reliably: V3 reported 6.67 GB both after
model load and at the end (Unsloth appears to reset the peak counter), so no VRAM figure is claimed.

## 4. Evaluation on the frozen held-out test sample

Same protocol as the baseline (`datasets/baseline-eval.ipynb`): the same 50 seeded test examples per
agent, greedy decoding, 512 new tokens, system + user prompt, 4-bit base. Token-F1 measures word
overlap with the reference only; the static checks below say more about usefulness. Neither proves
that generated code is correct (no patch or test was executed).

| Agent | Base F1 | V2 F1 | V3 F1 | V3 beats base on |
|---|---|---|---|---|
| debugging | 0.117 | 0.252 | 0.256 | 46 / 50 |
| code-review | 0.047 | 0.357 | 0.354 | 31 / 50 (exact match 0.24) |
| test-generation | 0.134 | 0.192 | 0.171 | 29 / 50 |
| documentation | 0.086 | 0.231 | 0.242 | 43 / 50 |
| devops | 0.260 | 0.594 | 0.571 | 46 / 50 (exact match 0.16) |

| Static check (n = 50) | Base | V2 | V3 |
|---|---|---|---|
| debugging: answer is a unified diff | 1 | 50 | 50 |
| debugging: diff touches the reference fix's file | 0 | 17 | 21 |
| test-generation: valid Python | 14 | 33 | 41 |
| test-generation: imports the reference's project module | 3 | 23 | 26 |
| devops: `bash -n` OK | 41 | 50 | 50 |
| devops: same main command as reference | 13 | 21 | 17 |

Notes: test-generation answers that were "invalid Python" were all cut mid-line by the 512-token eval
budget (same budget as the baseline). code-review's tuned model answers `No issues found.` on exactly
the 11/11 reference cases that say so. Base answers are long explanations (median 200–300 words);
tuned answers follow each agent's format and the reference length.

**Conclusion:** fine-tuning clearly improved format compliance and reference similarity for five
agents; V2 and V3 are equivalent within the noise of n = 50; Unsloth gave the same quality at
~1.8× per-GPU throughput. V3 is the selected adapter.

## 5. Code-analysis: a documented negative result

| Attempt | Training data | Result on vulnerable test functions |
|---|---|---|
| V2 | old build: 2.1 % vulnerable, answers mostly "unknown CWE" | recall **0 / 72**, FP 0 / 72; answered the same sentence 144/144 times (`ca-eval-results-v2.zip`). Base model: recall 59/72 but FP 56/72, balanced accuracy 0.52 |
| V3 | rebuilt from official PrimeVul (`datasets/code-analysis/build_from_primevul.py`): every vulnerable function with CWE + name, NVD description and fix direction; plus its fixed version and a length-matched safe function (36 % vulnerable); projects of the official test split excluded | 50-example sample: recall **1 / 21**, FP 1 / 29. Format correct (Summary / Finding / Next step) |

Interpretation: with function-level input only, the model finds no signal that separates a vulnerable
function from its fixed version, and falls back to the majority answer. This matches published
PrimeVul results, where even much larger models are close to chance on paired functions.
Decision: Forge's code-analysis agent does **not** use the adapter (base model + the existing static
security checks); the other five agents use V3. The 100 + 100 code-analysis eval of V3
(`datasets/eval-code-analysis.ipynb`) is a confirmation run.

## 6. Limits
- n = 50 per agent; differences of a few points between V2 and V3 are not significant.
- No execution-based metric yet (pass@k, applying patches, running generated tests): planned in the
  final benchmark (section 11).
- Generalisation outside these datasets (catastrophic forgetting) was not measured.
- The baseline eval loss at step 0 was not recorded, so the size of the very first improvement is
  seen only in the training loss (≈ 2.2 → 1.25 over the first 100 steps).

## 7. Running the adapter in Forge (23/11/2026)

**Artifact.** The V3 adapter is converted to a GGUF LoRA with llama.cpp's own converter (same tag
as the local `llama-server`, b10999), no merge and no re-quantisation of the base model:

```powershell
$env:PYTHONPATH = 'gguf-py'   # inside the llama.cpp b10999 source tree
python convert_lora_to_gguf.py --base training\tokenizers\Qwen2.5-Coder-7B-Instruct --outtype f16 `
  --outfile %USERPROFILE%\Models\forge-adapter-v3\forge-lora-v3-f16.gguf %USERPROFILE%\Models\forge-adapter-v3
```

| | |
|---|---|
| File | `forge-lora-v3-f16.gguf`, 80.7 MB, 392 tensors (r=16 A/B pairs on 7 projections × 28 layers) |
| SHA-256 | `b86956715d7cc1ed036ada3255cda82b238a70b3b39378b563799dc176b27730` |
| Base model | the existing `qwen2.5-coder-7b-instruct-q4_k_m.gguf` (unchanged) |
| Inspector | `python -m app.model_artifact <file>` now reports `gguf_lora_adapter` (not loadable with `-m`) |

**Start.** `scripts/start-forge.ps1 -LoraPath %USERPROFILE%\Models\forge-adapter-v3\forge-lora-v3-f16.gguf`
adds `--lora <file> --lora-init-without-apply` to llama-server, sets the adapter's global scale to 0
(`POST /lora-adapters`), and exports `FORGE_LORA_PATH` to the backend.

**Per-agent selection** (`backend/app/model_adapters.py`): agent requests send
`"lora": [{"id": 0, "scale": 1.0}]` for debugging, code-review, test-generation, documentation and
devops, and `scale 0.0` for code-analysis (section 5). Every other request (chat, file analysis,
JSON tasks) is forced to `scale 0.0`, because the adapter was never trained on those prompts. The
agent response's `model` field reports the real identity (`<base gguf> + LoRA forge-lora-v3-f16`),
and `/api/model/status` lists the adapters llama-server really loaded.

**Finding during verification.** With llama-server b10999, `--lora-init-without-apply` still left the
adapter applied (`GET /lora-adapters` → scale 1.0) and a request without a `lora` field produced the
fine-tuned answer. Hence both the global scale reset in the start script and the explicit scale on
every backend request.

**Live check** (`scripts/verify_forge_lora.py`, evidence `docs/section3-training-20261123/forge-lora-live.json`,
CPU, Q4_K_M base + LoRA): Forge's real `run_agent` path on one held-out test case per agent.

| Agent | LoRA sent | Model reported | Answer (start) | Time |
|---|---|---|---|---|
| code-review | scale 1.0 | `… + LoRA forge-lora-v3-f16` | a ```` ```suggestion ```` block, 10 tokens | 17.5 s |
| devops | scale 1.0 | `… + LoRA forge-lora-v3-f16` | ```` ```bash ```` one-line command, 26 tokens | 19.2 s |
| code-analysis | scale 0.0 | base only | base model's Summary/Finding answer, 172 tokens | 53.8 s |

Same server, same code-review prompt: no field before the fix → fine-tuned answer; scale 0 → the base
model's long explanation; scale 1 → the fine-tuned ```` ```suggestion ```` answer.

## 8. GPU memory (28/11/2026)

Peak VRAM during training was **not recorded**: the V2 notebook did not log it, and in V3
`torch.cuda.max_memory_reserved()` returned 6.67 GB both after model load and at the end (Unsloth
appears to reset the counter), which is not a credible training peak. What is established on a
16 GB T4 (14.56 GiB usable): training with 4-bit base, LoRA r=16, batch 1 and gradient checkpointing
**fits at 1,024 tokens** (V2 and V3 completed); the first attempts at **2,048 tokens ran out of
memory** in the loss (sequence × 152k-vocabulary logits); and in the final benchmark, generation with
batch 8 on up-to-2,048-token prompts ran out of memory at 14.4 GiB in use. A future run should log
`torch.cuda.max_memory_allocated()` per step with a TrainerCallback.
