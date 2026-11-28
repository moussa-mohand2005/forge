# Post-training handoff

Use this runbook after downloading the Colab export. It does not modify the
training data and it does not start a model until the artifact check passes.

## 1. Place the export

Keep the export outside the repository when possible. An adapter or a
Hugging Face checkpoint is not directly loadable by `llama-server`.

## 2. Inspect the artifact

```powershell
.\scripts\check-model-export.ps1 -Path '<model-export-path>'
```

The command must report `artifact_type: gguf` and
`ready_for_llama_server: true`.

## 2b. LoRA adapter (current setup, 23/11/2026)

The selected fine-tune is a LoRA adapter, kept separate from the base model:
`C:\Users\LENOVO\Models\forge-adapter-v3\forge-lora-v3-f16.gguf` (converted with llama.cpp `convert_lora_to_gguf.py`, see
docs/section3-training-2026-11-23.md §7). The inspector reports it as `gguf_lora_adapter`;
it is loaded with `--lora`, never with `-m`:

```powershell
.\scripts\start-forge.ps1 -LoraPath 'C:\Users\LENOVO\Models\forge-adapter-v3\forge-lora-v3-f16.gguf'
```

The backend applies it to debugging, code-review, test-generation, documentation and devops only;
code-analysis and all other requests stay on the base model (backend/app/model_adapters.py).

## 3. Start Forge with the selected model

```powershell
.\scripts\start-forge.ps1 `
  -ModelPath '<model-path>\forge-finetuned.gguf' `
  -ContextSize 4096 `
  -Threads 8
```

## 4. Run project verification

```powershell
.\scripts\verify-project.ps1 -TrainingData
```

Do not use browser automation for this verification. It checks backend,
frontend, security policy, training-corpus format, API contracts, and the
production build.

## 5. Run the single-vs-team ablation

```powershell
.\scripts\run-agent-ablation.ps1 -SampleSize 3
```

The reports are written under `benchmarks/results/`. Review the comparison
before making quality claims about the fine-tuned model.

## 6. Preserve evidence

Keep the model artifact hash, training configuration, raw benchmark reports,
comparison report, and the project report together. Never replace the
pre-finetuning baseline with post-training results.
