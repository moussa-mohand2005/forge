# Forge Local Engineering Studio

Forge is a local React/FastAPI software-engineering workspace backed by a
local Qwen model. It can inspect a project folder, provide code context to the
model, route tasks to six specialist agents, inspect Git status/diff/history
read-only, discover CI checks, and run allowlisted checks through a local
Sandbox MVP after explicit approval.

Read the [full project report](docs/final-report.md) and the
[three-model CPU batching study](docs/cpu-batching-20261225/README.md).
The study includes raw trials, model hashes and a Docker acceptance check.

## Start locally

Requirements: Python 3.13+, Node.js, the local `llama-server.exe`, and the
Qwen GGUF model configured in `scripts/start-forge.ps1`. The launcher accepts
`-ModelPath`, `-LoraPath`, `-ContextSize`, `-Threads`, and `-PythonPath`.
PowerShell 7 is the supported shell; `start-forge.ps1`, `stop-forge.ps1` and
`test-start-forge.ps1` also run under Windows PowerShell 5.1 (checked
28/11/2026). The old PowerShell 5 baseline runner is superseded by
`backend/benchmark_real.py` and `scripts/compare_models_agents.py`.
Where to get the model, adapter and data: `docs/obtaining-artifacts.md`.

For a fresh checkout, install the project dependencies from its root:

```powershell
py -3.13 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm --prefix frontend ci
```

Create a local PostgreSQL database named `forg` and set `FORGE_DATABASE_URL`
for your local PostgreSQL role in `backend/.env`. Use `backend/.env.example`
as a template. Start Docker Desktop and run `scripts/build-sandbox-images.ps1`
to enable test execution in Forge.

```powershell
& .\scripts\start-forge.ps1
```

With the fine-tuned adapter (QLoRA V3, converted to a GGUF LoRA; see
`docs/section3-training-2026-11-23.md`). The base model stays unchanged; the
backend applies the adapter to debugging, test-generation, documentation and
devops. Code-review and code-analysis use the base model: the adapter missed
concrete regressions in local review checks:

```powershell
& .\scripts\start-forge.ps1 `
  -LoraPath "$env:USERPROFILE\Models\forge-adapter-v3\forge-lora-v3-f16.gguf"
```

On a different computer, pass `-ModelPath`, `-LlamaServerPath`, and `-PythonPath`
with your local file paths. See the [artifact setup guide](docs/obtaining-artifacts.md)
and the [project report](docs/final-report.md).

Inspect a model export before loading it; this command never loads model
weights and reports whether the path is a GGUF model, a GGUF LoRA adapter,
an HF checkpoint, or a PEFT adapter:

```powershell
Push-Location backend
 python -m app.model_artifact '<model-export-path>'
Pop-Location
```

PowerShell shortcut that fails unless the export is runtime-ready:

```powershell
 .\scripts\check-model-export.ps1 -Path '<model-export-path>'
```

The services listen on `127.0.0.1`: Qwen `8080`, API `8000`, and frontend
`5173`.

## Use the workspace

Open `http://127.0.0.1:5173/`, choose a project in Explorer, and select a source
file. The workflow bar above the editor leads through Analyze, Review, Generate
tests, Run tests, Quality & security, and CI/deploy. Analysis and generated
tests appear in the Forge panel on the right. Review generated code before
approving its Docker sandbox run. A missing Docker image disables Run tests
with its reason; prepare the Python and Node images with
`scripts/build-sandbox-images.ps1` when disk space permits.

The lower panel has Output, Quality, Security, Git & CI, Monitoring, and
Terminal tabs. GitHub CI is verified against the project's current commit;
configure `FORGE_GITHUB_REPOSITORIES` to allow a repository lookup. A local
private repository also needs `FORGE_GITHUB_TOKEN` or an existing `gh auth login`
on this computer. The GitHub CLI fallback uses its keyring login for read-only
CI requests; Forge does not copy the token into `.env`. A local check or
deployment plan never counts as a successful remote CI run. The
Research Results activity icon opens the measured model, quantization, prompt,
and agent comparisons with their limitations and source reports.

The current interface acceptance record and remaining demo steps are in
`docs/section13-ui-ux-acceptance-2026-12-13.md`.

## Verification

On a memory-constrained laptop sharing RAM with Docker Desktop, start from
stopped services and use the optional single-request mode. It disables
weight repacking and the host prompt cache. The default launcher keeps its
original settings. Running servers retain their previous options until restarted.

```powershell
& .\scripts\start-forge.ps1 -LowMemory -ContextSize 4096 -LoraPath "$env:USERPROFILE\Models\forge-adapter-v3\forge-lora-v3-f16.gguf"
```

With both sandbox images installed, run the real Docker acceptance check
from a Git checkout. It uses a temporary workspace and does not require a model.

```powershell
python scripts/verify_restored_workspace.py
```

Run the general checks with the project environment active.

```powershell
python -m pytest backend/tests -q
.\scripts\verify-project.ps1 -SkipApi
# Use the default command when the API is already running.
.\scripts\verify-project.ps1
# Add -RequireDocker when Docker Desktop's Linux engine and the sandbox image are ready.
.\scripts\verify-project.ps1 -RequireDocker
# Include the local starter dataset and verified real-data pilot checks.
.\scripts\verify-project.ps1 -SkipApi -TrainingData
Push-Location frontend
npm test -- --run
npm run test:coverage
npm run build
Pop-Location
```

The checks do not open a browser and do not require the model server. When the
API is enabled, the verifier also checks the full read-only tool allowlist and
the structured Metrics contract.

Run deterministic security-policy checks without model calls:

```powershell
python scripts/security-smoke.py --output benchmarks/results/security-smoke.json
```

The GitHub Actions workflow also compiles backend Python, validates the starter
dataset through `scripts/verify_starter_dataset.py`, stores backend coverage,
and uploads the frontend production bundle as an artifact.

Generate a local project-status report from existing artifacts without model calls:

```powershell
python -m backend.generate_project_report `
  --json-output docs/project-report.json `
  --markdown-output docs/project-report.md
```

The post-training handoff sequence is documented in
`docs/post-training-handoff.md`.

The research question, task matrix, metrics, reproducibility commands, and
explicitly deferred post-training work are documented in
`docs/research/evaluation-protocol.md`.

Run the platform release gate before starting fine-tuning:

```powershell
python scripts/release-readiness.py
```

It verifies the application, production frontend build, CI workflow, security
smoke artifact, documentation integrity, project report, Sandbox policy, and
dataset registry without making model calls or modifying source files.

Compare one agent with the multi-agent route after the local model and API are
running. This is read-only and writes only the benchmark report:

```powershell
python backend/benchmark_real.py --run --mode team --sample-size 3 `
  --output benchmarks/results/benchmark-team.json
```

Run both modes and generate the comparison in one command:

```powershell
.\scripts\run-agent-ablation.ps1 -SampleSize 3
```

Preview the commands without calling the model:

```powershell
.\scripts\run-agent-ablation.ps1 -WhatIf
```

Run the model-free platform smoke demo:

```powershell
python .\scripts\demo-smoke.py
```

## Safety boundaries

- Source text is treated as untrusted data.
- Git integration is read-only (`status`, `diff`, `log`).
- CI discovery creates a plan; it does not install dependencies automatically.
- Sandbox commands use `shell=False`, an allowlist for pytest and npm
  test/build/lint/typecheck checks, project-root containment,
  a scrubbed environment, timeout, bounded output, process cleanup, and audit
  JSONL records.
- Sandbox execution requires explicit human approval in the UI/tool contract.
- File edits use an exact-match replacement, create a local backup, write an
  audit record, and require explicit human approval; ambiguous matches are
  rejected without changing the file.
- The legacy `/api/sandbox/run` host runner is a local process boundary, **not**
  kernel/network isolation. Use it only for trusted local projects.
- Generated tests (`/api/tests/validate`) now require the Docker runner; they never
  fall back to host execution. Approval is checked before creating the temporary
  file, linked-parent escapes are rejected, and cancellation waits for cleanup.
- The Docker runner fails closed unless Docker Engine and the configured
  `FORGE_DOCKER_SANDBOX_IMAGE` are available; check `/api/sandbox/docker/readiness`
  before running. It uses a non-root UID, readonly root/workspace, no network,
  dropped capabilities, no-new-privileges, bounded CPU/memory/swap/PIDs and output.
  This is not a claim of immunity to container escapes or a compromised host.

Prepare the trusted Python/Node test images once (downloads happen at build time,
not while generated tests run):

```powershell
.\scripts\build-sandbox-images.ps1
```

Python projects use the installed pytest/pytest-cov tooling; the Node image
includes Vitest/coverage/TypeScript. Projects needing extra dependencies require
a separately reviewed image; missing dependencies are reported, not installed
by untrusted tests. The selected source workspace is readonly inside containers;
coverage/test-cache paths must use `/tmp`; Node config bundling has an additional
private 32 MiB tmpfs at `/opt/forge/node_modules/.vite-temp`. See the section-6 report for actual probe
results and model-test quality measurements.

## Data and training

Cleaned datasets and Colab notebooks live under `datasets/`. Fine-tuning is a
separate phase; the platform can be developed and verified with the current
local Qwen provider before the fine-tuned model is available.

### Pre-fine-tuning stop line

Run the local release gate before starting any training:

```powershell
pwsh -NoProfile -File scripts/verify-project.ps1 -SkipApi -TrainingData
```

The gate must report `ready_for_finetuning`. It does not claim that fine-tuning
has happened. The final dataset gate drops records above the 2,048-token
budget according to the explicit project policy. Prepare large archives on Colab/Kaggle with
`training/prepare_training_archives.py`; do not duplicate them locally.

For all final archives, use the sequential disk-safe wrapper:

```powershell
python training/prepare_all_archives.py `
  <COLAB_ROOT>/final-clean-2 <COLAB_ROOT>/final-clean-2-training-ready `
  --tokenizer-path <COLAB_ROOT>/training/tokenizers/Qwen2.5-Coder-7B-Instruct `
  --max-tokens 2048 --reserve-gb 8
```

Validate the manual license ledger before the final training gate:

```powershell
python training/validate_license_review.py datasets/final-clean-2/manifest.json
```

After the ledger and token-prepared archives are complete, the same checks can
be enforced through the project verifier with `-TrainingGate`.

The model-free five-minute demo can be checked with:

```powershell
python scripts/demo-smoke.py
```

The pre-training deterministic pipeline baseline can be recorded with:

```powershell
python scripts/performance-smoke.py --output benchmarks/results/performance-smoke.json
```

These timings cover local CI, quality, security, and manifest operations only;
model latency and GPU memory remain post-training measurements.

## Main API surfaces

- Project context discovery resolves common Python imports and project-local
  JS/TS aliases from tsconfig/jsconfig, retaining dependency provenance and
  reporting unresolved/partial context. Collection is bounded and never
  executes source/config; inference still uses the server tokenizer budget.
  See `docs/context-import-resolution-2026-10-16.md` for supported forms and limits.
- `/api/workflows/agent` uses the configured local model for automatic
  specialist selection (one short decision, 20-second routing deadline),
  rather than keyword rules. Explicit `agent_id` bypasses selection.
  Invalid decisions fail without running a fallback agent. Routing sees
  only the task; source context goes to the selected specialist. Routing
  latency and usage are recorded separately from specialist inference.
  See `docs/semantic-agent-routing-2026-10-16.md` for verification limits.
- `/api/chat`, `/api/analyze`, `/api/tests/generate`, `/api/tests/analyze-failure`
- `/api/chat/stream` and `/api/workspace/conversations/{id}/chat/stream`
  stream chat text as SSE `delta` events, followed by `done` or `error`.
  The UI displays text as it arrives; saved conversations persist the assistant
  reply only after successful completion. Interrupted text stays visible with
  an error and is not stored as a completed reply. Existing JSON routes remain
  available for integrations.
- Saved workspace chat lets Qwen select `reply` or `file_changes` from the
  current request and conversation context, without frontend keyword routing.
  Tool selection is a short structured inference before ordinary streamed chat;
  file requests return complete contents in that same structured inference.
  New files are created automatically after path and content validation; changes
  touching existing files remain proposals requiring approval. New-file writes
  never overwrite an existing or newly appeared file. Completed tool results
  are saved with the conversation and replayed on retries without writing again.
  Invalid tool output fails explicitly instead of falling back to a text answer.
- Chat and analysis request up to 2,048 output tokens per round; generated tests
  request up to 4,096. The server tokenizer checks the actual context capacity,
  removes older conversation turns when needed, and reduces the output budget
  to fit without cutting the selected source. When `finish_reason` is `length`,
  Forge automatically continues the same assistant message using llama.cpp's
  `continue_final_message` support, preserving whitespace and partial JSON.
  Streaming stays open across rounds; JSON results and saved replies are
  accepted only after successful completion. Continuation is bounded to four
  generation rounds, 8,192 completion tokens and 100,000 characters. A context,
  connection or continuation-limit failure is reported rather than claiming
  that an incomplete answer is complete.
- `/api/benchmarks/compare` (read-only baseline/post-training report comparison)
- `/api/model/status` (read-only llama-server connectivity probe)
- `/api/project/manifest` (bounded read-only inventory of languages, configs, and tests)
- `/api/project/report` (read-only project, telemetry, benchmark, and verification snapshot)
- `/api/training/readiness` (read-only fail-closed license/token/archive gate status)
- `/api/tests/validate` (approved temporary generated-test execution with optional coverage)
- `/api/files/edit` (approved exact-match replacement with backup and audit)
- `/api/agents`, `/api/agents/run`
- `/api/agents/team` (bounded sequential multi-agent comparison path)
- `/api/workflows/agent` (LangGraph agent selection and execution)
- `/api/sandbox/policy`, `/api/sandbox/run`
- `/api/sandbox/docker/policy`, `/api/sandbox/docker/readiness`, `/api/sandbox/docker/run`
- `/api/git/inspect`, `/api/ci/plan`
- `/api/quality/scan`, `/api/security/audit`
- `/api/deploy/plan` (read-only deployment suggestions; execution requires separate approval)
- `/api/tools`, `/api/tools/call`, `/api/workflows/inspect`

### Measured source quality (section 5)

`quality.scan` now includes versioned-tool provenance, source hashes, Python
Radon/Ruff metrics, TypeScript-compiler AST complexity/selected standards,
experimental maintainability indicators and bounded exact-line duplication.
The UI exposes measurements, missing values and scan limits. No source code is
executed or automatically fixed by this scan. JS/TS maintainability uses a
different experimental formula: do not compare it numerically with Radon MI.

The original-model development study is documented in
[`docs/section5-completion-2026-10-20.md`](docs/section5-completion-2026-10-20.md).
Its 12 cases preserve actual raw requests/responses and ground truth. The final
`comparison-report-v2.json` uses exact rule+line TP/FP/FN; only 3/4 model security
patches passed independent Docker tests, with the failed path fix rejected.
This is evaluation completion, not a claim of universal model correctness or
comprehensive security. Run `scripts/audit_section5_evidence.py` for the offline
score/source binding audit (requires the recorded Docker images, not inference).

The same allowlisted tools can be exposed over the stdio JSON-RPC bridge:

```powershell
Push-Location backend
python -m app.mcp_server
Pop-Location
```

The bridge supports `initialize`, `tools/list`, and `tools/call`; it does not
bypass the approval or Sandbox policies.

### Read-only sources and real MCP client

`GET /api/connectors` reports configured/unavailable sources without credentials.
The registry includes `documents.read`, `github.read` (allowlisted repositories,
documents and issues), and `database.read` (allowlisted sources/tables/columns,
no caller SQL). Configure the optional variables in `backend/.env.example`.
GitHub and databases remain unavailable until explicitly configured; status is
configuration metadata, not a connectivity claim. No external writes are supported.

The assistant's **Read-only sources** panel previews and attaches evidence to
**Tools → Run agent**, with per-conversation state and stale-preview protection.
Agent workflow requests accept up to three `connector_calls`, run through the
official SDK client and the fixed local MCP server before inference. Evidence
is untrusted; it cannot approve mutations or recursively invoke tools.

MCP mutation is disabled by default. Trusted hosts must explicitly enable it and
obtain independent human approval; model-supplied `approved` is not authorization.
The standard SDK subprocess, live public GitHub/SQLite reads, original-model
assistant lookup, multilingual routing results and limitations are documented in
[the section 7 runbook](docs/section7-integration-2026-10-16.md).
