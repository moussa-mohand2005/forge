# Pre-fine-tuning runtime audit — 2026-10-12

## Decision and scope

A frozen Qwen/Phi baseline on the latest derived dataset is **not yet established**. Qwen's local quantized artifact is present and fingerprinted; Phi is not present in the inspected inventory. The dataset benchmark still loads the earlier candidate bundle, discards individual predictions, and lacks semantic and executable correctness scoring. Local GPU fine-tuning is not supported by the observed hardware/PyTorch configuration, and training is not authorized.

Audit workspace: `C:/Users/LENOVO/Downloads/project Pr lotfi`. Observations were collected on 2026-10-12, approximately 21:10–21:24 Africa/Casablanca (UTC+01:00). This is a report-only sidecar: no training, model inference, dataset-code execution, installation, download, service start/stop, external write, checklist edit, or code/data edit was performed. The sole intentional workspace write is this document through `apply_patch`. No credential stores, `.env` contents, or tokens were read. No internet lookup was needed: claims below concern local observations and inspected source, not current upstream availability.

No applicable `AGENTS.md` was found in the workspace search or its checked ancestor directories. `git status --short` returned “not a git repository”; there is no Git diff/commit provenance available for this checkout. File hashes provide the reproducibility anchors instead. The using-superpowers workflow and verification-before-completion skill informed the evidence checks; no implementation workflow was invoked for this audit.

## Dataset to freeze

Treat `datasets/training-semantic-screened-20261012/manifest.json` as the latest derived baseline candidate. This selection is supported by `docs/semantic-resolution-20261012/README.md` and the bundle's resolution/verification reports, rather than by the older `final-clean-2` directory name.

- Fresh manifest SHA-256: `efb307c99ff25479959a1591481024ff1f54bdcd2d4bca38744e6c791f8bfe50`.
- Parent repaired manifest SHA-256 recorded in the manifest: `8d5a9d97c9160833ae155bb26e3822981b3156dbb4047fd15d9f586d7ac2f954`.
- Manifest/resolution report total: 580,617 retained records; 59 quarantined from the repaired bundle. Counts below are manifest counts, not a fresh full-row recount.
- All eight archive hashes were freshly recomputed and matched `build_stats.sha256`. ZIP member inventories were read: each has `train.jsonl`, `validation.jsonl`, and `test.jsonl`. One test row per archive was parsed for schema/metadata inspection only. Archives were not extracted and their code was not executed.
- Fresh invocation of `training/validate_training_gate.py` returned `ready: true`, `errors: []`, all eight datasets. Inspection of that validator shows it checks recorded token statistics and archive existence, plus license policy when enabled. It does not independently recount all tokens, verify hashes, or approve semantics.
- `semantic-readiness.json`, `semantic-resolution-report.json`, and `independent-verification.json` explicitly retain `training_approved: false`. The prior group-separation artifact reports zero conflicts across 326,127 known keys; this audit did not rerun full equality/group verification. Fuzzy duplicates, forks, benchmark contamination, broader CVE review, and task/language balance remain unresolved.
- Current manifest policy sets `license_review_required: false`. This audit adds no new license approval gate and makes no legal-clearance claim.

| Archive prefix (suffix `-training-ready.zip`) | Train | Validation | Test | Fresh SHA-256 |
|---|---:|---:|---:|---|
| code-analysis | 11,909 | 2,188 | 1,374 | `cf3a6f86d7d0b8813af74c339cfc8939ca83cde01af1a1c10bf790a77c703a5a` |
| code-review-code-refinement | 53,937 | 5,715 | 6,111 | `33173750d938d738b481e708f2c7c87bddf8d36892b67f68c0ec7ca7aff99150` |
| code-review-comment-generation | 6,005 | 1,169 | 610 | `9d934b2a95caede0a8cebac946d14c004ddc9a601da7478126cc0d964a5e8a57` |
| code-review-diff-quality | 24,696 | 2,613 | 4,052 | `79d13b763befe0a508467473fdf64b84a383a5201c1a8b43a5874193cf06829d` |
| debugging | 804 | 31 | 11 | `ae03b05eee9b18d444f4d1c3ac69d9865632aea8ee38a87c6da955859d796f9f` |
| devops | 10,041 | 1,271 | 1,283 | `2767973070395bc1d12c2400ffa9344ae4f802406d96adc1096b71a61cd3f048` |
| documentation | 55,075 | 8,089 | 7,281 | `a43f6e470acd949fbeaf7f288c02c9e4ae88722c0ec12698a7e3f7bd2239c40c` |
| test-generation | 302,103 | 36,448 | 37,801 | `558ded6b3c05bf4d9f80b1a571e2aac3405b2a80d6c4834954903237cf6c60c3` |

## Model and runtime inventory

### Qwen

Configured by `scripts/start-forge.ps1`:

```text
Model: C:/Users/LENOVO/Models/Qwen2.5-Coder-7B-Instruct/qwen2.5-coder-7b-instruct-q4_k_m.gguf
Bytes: 4683073536
SHA256: 509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c
Server: C:/Users/LENOVO/Tools/llama.cpp/b10999/llama-server.exe
--version: 0.4.1-dev (build 10999, commit b04d4e567)
Compiler: Clang 20.1.8, Windows x86_64
Server EXE SHA256: 7f87cd6a3cc28b6dfeb1e7a73393b8fdae99530c69bbec42f34fa9b980505f24
Server implementation DLL SHA256: 483728c50137814f34baedde2b7a23a426bf2979204702e4b94800b454823b94
llama.dll SHA256: 53f0b9d068ec233c4dc10acee9c9c5ced83546ed7d17c3028e80261cc837a501
```

Read-only GGUF header/metadata parsing confirms magic `GGUF`, format version 3, 339 tensors, architecture `qwen2`, model name `Qwen2.5 Coder 7B Instruct GGUF`, size label `7B`, 28 blocks, embedding size 3584, 28 attention heads/4 KV heads, `general.file_type=15`, and quantization version 2. The filename identifies Q4_K_M; no inference accuracy or tensor-integrity test was performed. Embedded UTF-8 chat-template SHA-256 is `d5495a1e5db0611132a97e46a65dbb64a642a499421228b9c8b93229097fa9a4`.

The GGUF reports architectural context 131,072; this is **not** the active server context. Launcher defaults are `-c 8192 -t 8 --host 127.0.0.1 --port 8080`, without an explicit seed, alias, GPU-layer setting, or full sampler configuration. No listener was observed on 8080 or 8000 and no llama process was found. Thus no live `/props` or actual loaded-model identity could be verified.

The complete GGUF's original download repository/revision was not established. Its model directory contains an incomplete 1,656,750,080-byte cached download and a lock, but no completed download metadata establishing the source URL. Preserve it; this audit did not delete anything. A verified byte hash identifies the local artifact, but does not prove its upstream source or equivalence to an FP16 training checkpoint.

Local tokenizer/config source: `training/tokenizers/Qwen2.5-Coder-7B-Instruct`, catalogued as `Qwen/Qwen2.5-Coder-7B-Instruct`. Each of six local Hugging Face `.metadata` files records revision `c03e6d358207e414f1eca0bb1891e29f1db0e242`; the user HF cache's `refs/main` agrees. That cache had no observed snapshot weights. Tokenizer revision is not evidence that the separate GGUF was converted from that revision.

| Tokenizer/config file | SHA-256 |
|---|---|
| config.json | `c0242402ad6a13b331ea320feea8c7e3776ffb7a4eff0757b9cd667e116d9a28` |
| generation_config.json | `1a628a5775bc69cde01c6749a531150ca4d3189652c618a174f7077923acf3b1` |
| merges.txt | `599bab54075088774b1733fde865d5bd747cbcc7a547c5bc12610e874e26f5e3` |
| tokenizer_config.json | `959e7f1d9a1b7641a6d6ce05ca97b75c7894fcb66cbe5a040406458fb1128ee4` |
| tokenizer.json | `c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539` |
| vocab.json | `ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910` |

The first tokenizer hash command also encountered the `.cache` directory; six actual file hashes were returned. The directory error is not a missing tokenizer file.

### Phi and Ollama

`Get-Command ollama` found no executable. No Ollama process or listener on 11434 was observed. The default `.ollama/models`, `AppData/Local/Programs/Ollama`, and `AppData/Local/Ollama` locations were absent. No override was found for `OLLAMA_MODELS`, `OLLAMA_HOST`, `HF_HOME`, `HUGGINGFACE_HUB_CACHE`, or `TRANSFORMERS_CACHE` in the audit shell. `LLAMA_SERVER_URL` was also unset there; another future process could have a different environment.

The recursive `C:/Users/LENOVO/Models` inventory contained the Qwen GGUF and its cache files only. The checked HF hub contained only the Qwen tokenizer repository reference. No Phi artifact, exact variant, digest, or tokenizer was found in these locations or the inspected runtime configuration. This is a bounded inventory, not a whole-disk assertion. The project uses llama.cpp HTTP inference; Ollama is not a necessary dependency for the current path. Merely installing Ollama would not resolve the baseline gaps.

## Hardware and installed dependencies

Fresh CIM/CLI observations:

| Resource | Observation and practical constraint |
|---|---|
| OS | Windows 10 Professionnel, 10.0.19045, 64-bit |
| CPU | Intel Core i5-8350U @ 1.70 GHz; 4 cores / 8 logical processors |
| RAM | 16,607,080 KiB visible (15.84 GiB); 3,820,904 KiB free (3.64 GiB) at probe time |
| GPU | Intel UHD Graphics 620, driver 31.0.101.2135; CIM AdapterRAM 1,073,741,824 bytes, not a reliable discrete VRAM budget |
| NVIDIA/CUDA | No NVIDIA controller observed; `nvidia-smi` absent from PATH; PyTorch CUDA build unavailable, zero devices |
| Disk C: | 15,076,806,656 bytes free (14.04 GiB), 240,289,251,328 used; Temp is the same volume |
| Docker | CLI 28.4.0 build d8eb465; `docker info --format '{{.ServerVersion}}'` failed because `dockerDesktopLinuxEngine` pipe was absent |

The Qwen file alone is 4.36 GiB, larger than available RAM at the probe. CPU mmap inference may still be possible with reclaimable memory/pagefile, but context/KV-cache and API overhead add pressure; no throughput or safe context size has been demonstrated. Run models sequentially, with one request in flight, after checking current resources. Do not infer local 7B training capacity from quantized CPU inference. No GPU training environment or cloud runtime was inspected.

Python launcher inventory: `C:/Python313/python.exe` is 3.13.3; `C:/Users/LENOVO/AppData/Local/Programs/Python/Python311/python.exe` is 3.11.9. Project `.venv-pipelines/Scripts/python.exe` is 3.13.3, with `include-system-site-packages=true`. A normal `-B -P` probe confirms user-site loading is enabled. Most packages below reside at `C:/Users/LENOVO/AppData/Roaming/Python/Python313/site-packages`, not inside the venv.

| Dependency | Observed local version/status |
|---|---|
| torch | Distribution 2.12.0; runtime `2.12.0+cpu`, `torch.version.cuda=None`, `cuda.is_available()=False`, device count 0 |
| transformers / tokenizers | 4.57.3 / 0.22.1 |
| huggingface-hub / safetensors | 0.36.0 / 0.7.0 |
| numpy / pyarrow | 2.3.5 / 22.0.0 |
| fastapi / httpx / uvicorn | 0.124.0 / 0.28.1 / 0.34.0 |
| pydantic / langgraph | 2.12.5 / 1.1.9 |
| pytest / nbformat | 9.0.2 / 5.10.4 |
| tree-sitter / tree-sitter-javascript | 0.25.2 / 0.25.0, installed in the project venv |
| sentence-transformers | 5.1.2 installed; no baseline integration observed |
| accelerate, peft, bitsandbytes, trl, datasets, unsloth | Not found in checked project/system/user distribution metadata |
| evaluate, sacrebleu, rouge-score, bert-score | Not found in the checked metadata |

Python 3.11 had NumPy 1.26.4 but none of the checked training libraries. Isolated `-I` probes initially hid user-site packages; explicit user-site distribution enumeration and a normal runtime torch probe corrected that limitation. Package presence is not full dependency compatibility validation. No pip install/check, training-library initialization, or model weight loading was attempted.

`training/pipelines/requirements.txt` declares preparation dependencies (`pyarrow>=18,<24`, `transformers>=4.45,<5`, tree-sitter ranges), not a pinned training environment. `backend/requirements.txt` pins core API packages but does not define a QLoRA stack. The three discovered project notebooks were statically parsed as JSON; they are cleaning/preparation notebooks, with no observed SFTTrainer/TrainingArguments/QLoRA/trainer.train setup. No executable fine-tuning entrypoint, pinned training lock, or verified Colab/Kaggle training notebook was found in the inspected project sources.

## What the evaluation paths actually measure

| Path | Implemented | Missing / implication |
|---|---|---|
| `scripts/run-baseline.ps1` + `benchmarks/baseline_tasks.json` | Five sample-frontend fixtures; source SHA-256, request/response snapshots, timing, contract evaluator | Not the final dataset baseline; no model-byte/config lock or executable scorer |
| `backend/app/evaluation.py` | Contract checks; clean fixture empty-findings pass; labelled finding line recall/precision | `execution='not_run'`, `semantic_review='required'`; matching locations leave status `review`; no diagnosis/fix correctness proof |
| `backend/benchmark_real.py` | Reads `test.jsonl`; HTTP inference; nonempty rate, latency, lexical reference coverage, keyword task score | Hard-coded old bundle; no manifest argument/model digest; no semantic scorer or code execution; saves aggregates only |
| `backend/app/docker_sandbox.py` | Real Docker command builder, resource caps, no network, read-only mounts, exit/test-output summaries | Engine unavailable; not connected to benchmark predictions; no repository/language harness for corpus tasks |
| `backend/app/telemetry.py` | Real latency/token/status event logging | Model/dataset versions can be defaults or environment strings; quantization/context default to `unknown`; not an immutable experiment manifest |
| `docs/research/evaluation-protocol.md` | Describes intended correctness, safety, efficiency and reliability measures | Protocol intent is not evidence that held-out semantic or executable scoring exists |

The cheap lexical/task signals are implemented diagnostics, not fake numeric placeholders; **semantic correctness and executable verdicts are unimplemented in the baseline path**. The evaluator's `not_run`/`required` values honestly expose that gap. Docker/local sandbox support elsewhere in the app must not be reported as benchmark execution coverage.

Specific loader/reproducibility gaps in `backend/benchmark_real.py`:

1. Lines 19–30 use `datasets/final-clean-2/*-final.zip`. CLI lines 211–219 expose no manifest/dataset/model/seed argument. No existing command can switch this runner to the semantic-screened manifest.
2. `read_test_rows` takes the first N records in archive order. Its combined code-review list returns when N is reached, usually sampling comment-generation only and omitting refinement/diff-quality entirely.
3. `extract_request` drops stored system messages, truncates user/code strings to character budgets, reads metadata `language` but misses observed `lang`/`programming_language`, and misses some path keys such as `old_path`. `AgentRequest.task` itself is limited to 12,000 characters. Frozen sampling must not silently change task inputs to fit this API.
4. `AGENT_SPECS` adds different task/output contracts. Generic Markdown review output differs from refinement code and diff-quality labels; DevOps Plan/Commands/Verification differs from a command reference. The transformation must be explicit or direct stored-message inference used for the corpus baseline.
5. `run_real` discards row IDs, references, prompts, generated text, returned model, usage and per-example outcomes after aggregation. Saved means cannot be independently rescored.
6. Sampling temperature is 0.1 for agents; initial output budgets are 2,048 tokens (4,096 for test generation), with up to four continuation rounds/8,192 total tokens in `inference.py`. No explicit seed/sampler lock exists. Client benchmark timeout is 180 seconds versus 300 seconds in the agent service. Slow CPU requests can time out at the benchmark first.
7. The 2,048-token dataset cap was measured using the Qwen training chat template including the target. It does not prove Phi token fit or API-expanded inference fit. Runtime `token_budget.py` uses `/props`, `/apply-template`, `/tokenize` and a 32-token margin, and may reduce available generation tokens. Freeze and record those effective values for each model.

Historical `backend/benchmark-baseline-final.json` contains six aggregate agent results with 10 samples each and some truncations, but no dataset/model digest or raw predictions. `backend/benchmark-pre-finetuning.json` is `validate-only` and names older source archives. `benchmarks/results/preflight-requests-20261012.json` is described by the prior preflight as request validation. None establishes a frozen Qwen/Phi baseline on this manifest. Historical latency must not be used as a current hardware measurement.

## Concrete next actions, in order

These actions are recommendations for a later implementation/run. They were not performed because this request limits writes to the audit report and forbids environment/service changes.

1. **Freeze experiment inputs before inference.** Add a new `benchmarks/config/pre-finetuning-20261012.json` containing the exact manifest/archive hashes above, explicit model artifact identities, tokenizer/template hashes, experiment kind, sampling seed/order, selected record IDs/content hashes, split=`test`, budgets, generation settings, continuation policy and source hashes. Add `benchmarks/results/pre-finetuning-20261012/samples.jsonl` with fixed selection across all eight tasks. Keep validation for development decisions and never train on test records. With only 11 debugging test rows, report the limited sample denominator. Preserve the known contamination/semantic uncertainty.
2. **Implement a manifest-driven corpus runner.** Add `backend/benchmark_frozen.py` (proposed, currently absent) or extend `backend/benchmark_real.py` with manifest/hash verification, per-subtask stratified fixed sampling and durable per-record raw outputs. Prefer direct stored system/user messages for the corpus comparison, withholding assistant references from inference; retain the API-transformed agent benchmark as a separately named platform experiment. Persist every error and excluded/over-context row in the denominator. Record request/response, model identity, effective context/output tokens, usage, finish reason, retries, continuation, latency, and runtime config; stream from ZIP without extracting or executing code. Any chosen truncation policy must be explicit and identical in task meaning across models.
3. **Resolve Phi identity and artifact source.** Select an exact Phi variant, source repository/revision, quantization, tokenizer and llama.cpp compatibility. Locate an already available artifact first; otherwise acquisition is a separate future environment change. Freeze bytes/digest and embedded template before use. Do not invent a Phi filename or treat `DEFAULT_MODEL_NAME='Qwen2.5-Coder-7B-Instruct'` as runtime identity; require actual server model metadata and a matching artifact hash. Recover Qwen's original source/revision if possible; until then label it the local Q4_K_M byte-frozen baseline, with provenance incomplete.
4. **Implement semantic scoring and task eligibility.** Add `backend/evaluate_frozen.py` and a versioned rubric, or extend `backend/app/evaluation.py`, preserving lexical signals only as diagnostics. Diff-quality needs established source-label meaning; refinement needs requested-change/correctness assessment; documentation/review needs evidence-grounded human adjudication; debugging/test generation needs repository fixtures/oracles. Record reviewer decisions and uncertainty per row. Report semantic and execution coverage separately from success rates. An embedding similarity library alone does not establish correctness.
5. **Prepare executable evaluation only for supported tasks.** Later verify an approved isolated runner and pre-existing pinned image digest, then build task-specific fixtures. Methods2Test is Java/JUnit-oriented while existing sandbox images are Python/Node; metadata excerpts alone are not complete buildable repositories. Debugging needs the recorded base commit/test patch and dependencies. Unsupported/missing fixtures must be `not_run`/`unavailable`, not pass/fail. This audit authorizes no dataset execution, image build, engine start, package retrieval, or shell-command execution from NL2Bash targets.
6. **Run and archive frozen Qwen and Phi inference before training.** First check current RAM/disk, server identity, template endpoints and context. Use one model at a time and concurrency 1. Freeze versions/configs and store raw outputs plus semantic/executable reviews on the same selected rows. Reuse that manifest/sampling lock for later post-training comparison. A prompt change or quantization change creates a new experiment, rather than overwriting the baseline.
7. **Prepare the eventual training environment separately, without starting training.** Choose an actual GPU runtime, inspect its accelerator/VRAM/disk, then prepare a compatible pinned training lock/notebook for torch, transformers, accelerate, PEFT, TRL, datasets and the selected quantization backend. Inspect required full HF checkpoint artifacts and revisions; the local inference GGUF/tokenizer does not supply a normal HF LoRA training checkpoint. Current audit gives no exact training-memory guarantee and no approved install command. Preserve the explicit no-training boundary.

### Existing commands and future run contract

Run these from the workspace root to reproduce read-only checks; they do not establish a scored baseline:

```powershell
Set-Location -LiteralPath 'C:/Users/LENOVO/Downloads/project Pr lotfi'
& '.\.venv-pipelines\Scripts\python.exe' -B training/validate_training_gate.py datasets/training-semantic-screened-20261012/manifest.json
Get-FileHash -Algorithm SHA256 -LiteralPath 'datasets/training-semantic-screened-20261012/manifest.json'
Get-ChildItem -LiteralPath 'datasets/training-semantic-screened-20261012' -File -Filter '*.zip' | Get-FileHash -Algorithm SHA256
& 'C:/Users/LENOVO/Tools/llama.cpp/b10999/llama-server.exe' --version
Get-FileHash -Algorithm SHA256 -LiteralPath 'C:/Users/LENOVO/Models/Qwen2.5-Coder-7B-Instruct/qwen2.5-coder-7b-instruct-q4_k_m.gguf'
docker --version
docker info --format '{{.ServerVersion}}'
```

The current baseline commands exist, but write reports/call services and were **not run** here. They are useful only for the current fixture/old-candidate diagnostic paths:

```powershell
& '.\scripts\run-baseline.ps1' -ApiBaseUrl 'http://127.0.0.1:8000' -OutputPath 'benchmarks/results/fixture-baseline.json'
& '.\.venv-pipelines\Scripts\python.exe' -B backend/benchmark_real.py --run --mode single --sample-size 3 --parallel 1 --output benchmarks/results/old-candidate-diagnostic.json
```

There is no honest ready-to-run command for the requested frozen final-manifest comparison today. Implement the following **new CLI contract** in step 2 before attempting these commands; the named file/flags do not currently exist:

```powershell
# Proposed runner: --validate-only verifies locks/samples without inference.
& '.\.venv-pipelines\Scripts\python.exe' -B backend/benchmark_frozen.py --config benchmarks/config/pre-finetuning-20261012.json --validate-only
# Proposed runner: run only against the already verified, explicitly started local server.
& '.\.venv-pipelines\Scripts\python.exe' -B backend/benchmark_frozen.py --config benchmarks/config/pre-finetuning-20261012.json --model-id qwen-local-q4km --run
& '.\.venv-pipelines\Scripts\python.exe' -B backend/benchmark_frozen.py --config benchmarks/config/pre-finetuning-20261012.json --model-id phi-frozen --run
```

Server startup is a later service change. The existing Qwen launcher is `scripts/start-forge.ps1`; it also starts the API/frontend and cannot be treated as an inspection command. After the missing config/artifact decisions, a dedicated inference-only launcher should explicitly pin model, alias, CPU/GPU placement, context, threads, seed and sampler defaults, and capture `/props` and `/v1/models`. Do not copy the 131,072 architectural context into a local launch command without a measured resource test. Phi startup cannot be specified honestly until its artifact and compatible template are chosen.

## Evidence index and provenance

Primary local evidence: `scripts/start-forge.ps1`; `scripts/run-baseline.ps1`; `scripts/evaluate-response.py`; `backend/benchmark_real.py`; `backend/app/{evaluation,agents,agent_service,llm_client,inference,token_budget,telemetry,docker_sandbox}.py`; `benchmarks/baseline_tasks.json`; `docs/research/evaluation-protocol.md`; `training/validate_training_gate.py`; `training/pipelines/{requirements.txt,source-provenance-catalog.json}`; `backend/requirements.txt`; the semantic-screened manifest and four readiness/verification reports; local model/tokenizer metadata; fresh CIM, executable/version, distribution metadata, torch and Docker probes. Project scripts were inspected before the read-only gate was invoked with `-B`; dataset programs were never invoked.

The source-provenance catalog is a local triage artifact, not fresh remote verification. It identifies CVEfixes v1.0.8 (Zenodo 13118970), CodeReviewer (Zenodo 6900648), SWE-Gym revision `bb94ed9e39bbeb96a7fcbfb533b80f25a7fd59cb`, Methods2Test `574b84b633eaaa0efb83afd80b29878a9537ed90`, NL2Bash `d6b9f5bdff45621d190134e31ab63b7bf7002190`, and CodeSearchNet Python `bd0cf261e357a3eb5c8fba490d23ec1a1cd59555`. Its JavaScript CodeSearchNet revision is explicitly unpinned. TestGenEval/BugsJS are evaluation-only candidates there. These upstream references are not proof of complete local executable fixtures or of row-level source provenance; freeze the actual baseline row metadata as well.

| Inspected source | SHA-256 |
|---|---|
| backend/benchmark_real.py | `61875ed6a4feeb0d780536700c69ff6f2758459de7353db6c2263634956eae20` |
| backend/app/evaluation.py | `df49621a2b3a3d0f0fe2c1499bcf99a2f28400bd89d81d45d2733b686991c356` |
| scripts/run-baseline.ps1 | `21ab948076d3644bcda9496a9cd1097e6c759d360258db1aa80960ab185dee2c` |
| backend/app/agents.py | `e133cc22e02be1319e0485a306bf0b51829bee004cbf08f5369af605d29e17f9` |
| backend/app/inference.py | `8920ebd5625cbbc2b778550213e85daf78ac4b1e9c68adecb4c15a863deb14ff` |
| scripts/start-forge.ps1 | `b9fbc186b14893b064f8da5b3a9644e90f47bc660dc54b7f750eecb26bdf889e` |
| backend/app/agent_service.py | `3585db2006fad8e3f93275bf377b4233067686b818c1415f0fbafb7370d33182` |
| checklist_llm_software_engineering_project_ar.md (preserved) | `c268649f0e26630292475f9a8790f958bf7450253eaab3419e090bc9d835b9d7` |

The audit establishes artifact availability and runtime gaps. It does not establish baseline correctness, approve corpus semantics, clear contamination, or approve/start training.
