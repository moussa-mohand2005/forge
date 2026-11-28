# Obtaining the artifacts that are not in Git

Git holds the code, notebooks, reports and small evidence files. Model weights, the LoRA adapter,
datasets and raw dataset sources are excluded by `.gitignore` (`*.gguf`, `*.safetensors`, `*.zip`,
`*.jsonl`, `datasets/**/*.parquet`, `datasets/**/*.csv`). `scripts/prepublish_scan.py` checks that
nothing secret, private or heavy would be published (last run 28/11/2026: 753 files, 0 secrets,
0 personal e-mails, 0 heavy files; third-party commit e-mails in `docs/section1-audit-20261117/`
were masked before the first commit).

## Runtime

| Artifact | Where it comes from | Check |
|---|---|---|
| llama.cpp `b10999` (Windows CPU build) | GitHub release `ggml-org/llama.cpp`, tag `b10999`; unzip to `%USERPROFILE%\Tools\llama.cpp\b10999` | `llama-server.exe --version` |
| Base model `qwen2.5-coder-7b-instruct-q4_k_m.gguf` (4.68 GB) | Hugging Face `Qwen/Qwen2.5-Coder-7B-Instruct-GGUF`, revision `13fb94bfda8c8cf22497dc57b78f391a9acb426a` (Apache-2.0) | SHA-256 in `docs/section4-quant-20261116/artifact-verification-20261117.json` |
| Fine-tuned adapter `forge-lora-v3-f16.gguf` (80.7 MB) | Kaggle output of the V3 training notebook (`datasets/train-qlora-unsloth.ipynb` → `forge-qlora-unsloth-adapter.zip`), converted with llama.cpp `convert_lora_to_gguf.py` (commands in `docs/section3-training-2026-11-23.md` §7) | SHA-256 `b86956715d7cc1ed036ada3255cda82b238a70b3b39378b563799dc176b27730` |
| Optional: Phi-4-mini `Phi-4-mini-instruct-Q4_K_M.gguf` (2.49 GB) | `unsloth/Phi-4-mini-instruct-GGUF` @ `78eb92a46fc37e6b524df991ed9aca9bc6aa7b80` (MIT) | SHA-256 `88c00229914083cd112853aab84ed51b87bdf6b9ce42f532d8c85c7c63b1730a` |

Start Forge with them: `scripts/start-forge.ps1 -LoraPath <path to forge-lora-v3-f16.gguf>`.

## Data

| Artifact | How to rebuild | Check |
|---|---|---|
| Agent datasets `datasets/<agent>/{train,validation,test}.jsonl` | run `datasets/<agent>/prepare-<agent>.ipynb` on Kaggle (sources and revisions in each `manifest.json`); code-analysis: `python datasets/code-analysis/build_from_primevul.py <primevul dir> datasets/code-analysis <tokenizer dir>` from the official PrimeVul files (`colin/PrimeVul` @ `4fd7158322872d711e90f091dbd8673ef32cb1be`) | per-split SHA-256 in each `manifest.json` |
| Kaggle upload bundle `forge-datasets-v3.zip` | zip the six agent folders (train/validation/test + manifest) | SHA-256 in `docs/section3-training-20261123/artifacts.json` |
| Tokenizer (local copy) | `training/tokenizers/Qwen2.5-Coder-7B-Instruct` from `Qwen/Qwen2.5-Coder-7B-Instruct` @ `c03e6d358207e414f1eca0bb1891e29f1db0e242` | `docs/section3-training-20261123/tokenizer-pin.json` |
| HumanEval, MBPP (final benchmark) | downloaded by `datasets/final-benchmark.ipynb` from `openai/openai_humaneval` and `google-research-datasets/mbpp` (sanitized) | — |

Licences of every data source: `docs/dataset-cards-2026-11-23.md` (TestGenEval code is CC-BY-NC).
