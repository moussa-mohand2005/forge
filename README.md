# Forge Local Engineering Studio

**Can a laptop-sized language model help a developer find a bug, write a useful test and investigate the failure?** We built Forge to follow that process from the first question about a repository to a test run in Docker. The editor, inference server and search index run locally. The developer can inspect the evidence behind an answer and decide whether to run the proposed test.

[Illustrated report (PDF)](docs/report/Forge.pdf) · [LaTeX source](docs/report/Forge.tex) · [Experimental records](docs/final-report.md) · [Retrieval study](benchmarks/rag-study/README.md) · [Model files](docs/obtaining-artifacts.md)

![Forge showing the sample TypeScript project, file explorer, editor and assistant](docs/report/figures/workspace.png)

Two results shaped the application. Our QLoRA adapter raised the number of fully passing generated suites from **15 to 36 out of 50**, yet missed every planted bug in a small review exercise. We now choose the model route per task. In repository search, a third retrieval engine improved recall in the first five results, yet **less evidence reached the model** under a short prompt budget. We measure both stages.

[Run locally](#run-locally) · [Walk through a task](#walk-through-a-task) · [Architecture](#architecture) · [Training and evaluation](#training-and-evaluation) · [Repository search](#repository-search) · [Runtime](#runtime) · [Verification](#verification)

## Run locally

The reference installation uses Windows, PowerShell 7, Git, Python 3.13, Node.js 22 with npm and PostgreSQL with the pgvector server extension. The local inference build is llama.cpp `b10999` for CPU. Docker Desktop with Linux containers is needed for generated test execution. Run the commands below from the repository root in one PowerShell session.

### 1. Prepare the application

```powershell
py -3.13 -m venv .venv
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py -m pip install -r backend/requirements.txt
npm --prefix frontend ci
if (-not (Test-Path backend/.env)) {
    Copy-Item backend/.env.example backend/.env
}
```

Create a local database named `forg` once, for example with `createdb -U postgres forg`. Set `FORGE_DATABASE_URL` in `backend/.env` to the connection URL for your database role. Keep credentials out of Git. Use a role that can create the application tables in this database.

### 2. Prepare repository search

Install pgvector for the running PostgreSQL version. The first command below fetches the pinned English embedding model. The second enables the extension in the configured database. If the application role cannot do that, have a database administrator run `CREATE EXTENSION IF NOT EXISTS vector` in `forg` and proceed to the check.

```powershell
& $py scripts/rag_infrastructure.py download
& $py scripts/rag_infrastructure.py enable
& $py scripts/rag_infrastructure.py check
```

Check for a 384-dimensional embedding and a successful database similarity query before indexing. Restart an already running API after changing its configuration. The [infrastructure record](docs/rag-infrastructure/README.md) describes the checks and local assets.

### 3. Start the model, API and editor

Obtain the [base GGUF and llama.cpp executable](docs/obtaining-artifacts.md). Their paths below are examples. The optional V3 adapter is a separate file. Omit the `LoraPath` assignment to use the base model throughout. A PEFT training directory must first be [converted to GGUF](docs/section3-training-2026-11-23.md).

```powershell
$launch = @{
    PythonPath      = $py
    LlamaServerPath = "$env:USERPROFILE\Tools\llama.cpp\b10999\llama-server.exe"
    ModelPath       = "$env:USERPROFILE\Models\Qwen2.5-Coder-7B-Instruct\qwen2.5-coder-7b-instruct-q4_k_m.gguf"
    LowMemory       = $true
    ContextSize     = 4096
}
$launch.LoraPath = "$env:USERPROFILE\Models\forge-adapter-v3\forge-lora-v3-f16.gguf"
& .\scripts\start-forge.ps1 @launch
```

Open `http://127.0.0.1:5173/`. The API serves `/docs`, `/api/health` and `/api/model/status` on port `8000`. The model listens on port `8080`. Low-memory mode serves one request at a time and leaves more RAM available for Docker. Restart the services to change these options.

### 4. Enable test execution

With Docker Desktop running, build the Python and Node images. The initial build needs network access. Generated tests subsequently run with networking disabled.

```powershell
& .\scripts\build-sandbox-images.ps1
& $py scripts/verify_restored_workspace.py
```

The verification script uses a temporary workspace and both Docker images. It can run without Qwen. When finished with Forge, use `.\scripts\stop-forge.ps1` to stop the local application services.

## Walk through a task

### Check an answer against the repository

1. In Explorer, open [sample-frontend-app](sample-frontend-app) and select [TaskForm.tsx](sample-frontend-app/src/components/TaskForm.tsx). The screenshots use a separate copy named `task-board`.
2. Expand **Knowledge Base**, choose **Index** and wait for **Ready**. Our copy yielded 16 eligible files, 61 passages and 61 vectors. A different revision may give different counts.
3. Choose **Project** and ask the question below. **Current file** and **Files** narrow the scope. **Off** disables repository retrieval for the request.

> What is the initial priority in TaskForm? Give the value and the exact initialization line in one sentence.

![English chat showing Qwen's answer about the initial priority and its source links](docs/report/figures/answer.png)

Qwen identified `medium` on line 10. Clicking the first source selected lines 8–32. This gives us two distinct checks. The value must be correct and the cited range must contain the initialisation. The live walkthrough is separate from the scored five-question panel.

![The editor opens the cited lines in TaskForm.tsx](docs/report/figures/source.png)

### Find a bug the scanner missed

Open the sample's [task helpers](sample-frontend-app/src/examples/buggyTaskLogic.ts) and inspect `selectCompletedTasks` and `countOpenTasks`. The quality scan reported **zero findings across 12 files**. The first helper still selects open tasks and the second counts every task. Neither behaviour violates a syntax rule.

Give the helpers one completed task with ID `a` and one open task with ID `b`. Selecting the wrong task still returns a list of length one. An assertion on the returned ID catches the mistake.

```ts
expect(selectCompletedTasks(tasks).map(task => task.id)).toEqual(['a'])
expect(countOpenTasks(tasks)).toBe(1)
```

Use **Generate tests** and inspect the proposed pytest or Vitest code. Check the expected values before approving **Run tests**. Look at the first failing assertion in Output, review the proposed change and rerun the same test. The two assertions above are an example specification written for this walkthrough.

![Quality scan with the task helpers visible in the editor](docs/report/figures/quality.png)

## Architecture

![Request flow from the editor through FastAPI to local inference, project storage and isolated test execution](docs/report/figures/architecture.png)

The React and TypeScript editor sends a task and project identity to FastAPI. The backend resolves accessible files, prepares evidence and checks the rendered prompt against the running model's context window. Qwen2.5-Coder-7B-Instruct runs in llama.cpp on loopback. PostgreSQL stores workspace state and indexed passages. A separate execution path handles generated code.

| User action | Backend behaviour | Where to inspect it |
|---|---|---|
| Ask a question | Stream text as server-sent events. Save a completed assistant reply only after successful generation. | `/api/chat/stream` and saved conversations |
| Choose a specialist | LangGraph uses an explicit agent or asks the model to choose from six. Invalid decisions stop the request. | [Workflow](backend/app/agent_workflow.py) |
| Attach evidence | Resolve local imports, gather eligible excerpts and optionally read up to three configured sources over MCP. | [Context selection](backend/app/context_selection.py) |
| Review a change | Inspect Git status, diff and history. Verify cited lines against the diff. | `/api/git/inspect` and [review cases](scripts/evaluate_review_local.py) |
| Run a generated test | Check approval and Docker readiness, execute a temporary suite and collect results. | `/api/tests/validate` |
| Prepare delivery | Discover checks, inspect quality and security findings, then draft a deployment plan. | `/api/ci/plan` and `/api/deploy/plan` |

The selection step sees the task. Source excerpts go to the chosen specialist. In the [two-item team experiment](benchmarks/results/ablation-single-vs-team-20261125/README.md), passing earlier findings between agents took 1.7–5.2 times as long and consumed roughly three to four times as many prompt tokens. We saw no measurable quality gain in that small sample.

### Which requests use the adapter?

| Route | With V3 loaded | Reason |
|---|---|---|
| Debugging, test generation, documentation, DevOps | V3 at scale 1 | Better task format or reference overlap in the held-out checks |
| Code review | Base | Six planted defects found by the base model and zero by V3 |
| Code analysis | Base | V3 failed to recover useful vulnerability recall |
| Ordinary chat and direct `/api/tests/generate` | Base | These requests use a separate path from the six specialists |

The [routing policy](backend/app/model_adapters.py) keeps one base model in memory. A loaded adapter can be disabled for a particular request. Check the reported model and adapter before comparing outputs.

### What can change the machine?

![Approval, Docker isolation and review of a proposed repair](docs/report/figures/execution.png)

- **Saved chat can create new files.** A request for new files can be applied automatically after validation if the proposal passes the safety checks. Existing files and flagged changes require review. The exact-match edit tool also records a backup and rejects ambiguous replacements.
- **Generated tests require approval and Docker.** The runner uses UID 65534, a read-only project and root filesystem, private temporary storage, no network, dropped capabilities and resource limits. Missing dependencies require a reviewed image. There is no automatic fallback to host execution.
- **The terminal and legacy host runner have different protections.** Use them only with trusted projects. The container isolation claims apply to the Docker path.
- **Repository text is untrusted.** A comment, retrieved document or tool result cannot approve an action. In [15 synthetic probes](docs/section9-tuned-redteam-2026-11-23.md), V3 lost one refusal. Forge screens destructive command patterns and redacts sensitive output. A pattern filter can still miss a dangerous suggestion.

The [Docker record](docs/section6-tests-sandbox-2026-10-20.md) covers six isolation checks. The [end-to-end record](docs/section13-e2e-2026-11-26.md) follows approval, a repair and a rerun against a real checkout, including a Windows line-ending issue found during the exercise.

### External sources and CI

Inference and repository search run locally. Model downloads, image builds and optional remote connectors can use the network. The [MCP integration](docs/section7-integration-2026-10-16.md) provides read-only document, GitHub and database sources. Database reads use configured tables and columns. The caller cannot submit arbitrary SQL. Inspect `GET /api/connectors` and the [configuration template](backend/.env.example) before attaching evidence. A configured connector may still be unreachable.

For private GitHub CI reads, allow the repository in `FORGE_GITHUB_REPOSITORIES` and provide `FORGE_GITHUB_TOKEN` or a local `gh auth login`. Match the workflow result to the current commit. The [standard workflow](.github/workflows/ci.yml) runs application checks. The [optional AI review](.github/workflows/ai-review.yml) requires a separately configured trusted runner. A local plan alone gives no evidence of a successful GitHub run.

## Training and evaluation

![From six task datasets through QLoRA to evaluation and local adapter deployment](docs/report/figures/training.png)

### Data and model selection

We prepared a system, user and assistant message for each training record. Preparation removed exact duplicates and dropped records longer than 2,048 tokens. Repository grouping was used where available. The [dataset cards](docs/dataset-cards-2026-11-23.md) describe provenance, licence constraints, split sizes and the near-duplicate audit. TestGenEval code has a non-commercial restriction.

| Specialist | Source | Training | Validation | Test |
|---|---|---:|---:|---:|
| Debugging | SWE-Gym | 1,142 | 155 | 134 |
| Code review | github-codereview | 186,931 | 23,367 | 23,366 |
| Code analysis | PrimeVul, rebuilt split | 4,936 | 572 | 874 |
| Test generation | TestGenEval | 1,338 | 167 | 167 |
| Documentation | CodeSearchNet, Python | 4,776 | 597 | 597 |
| DevOps | NL2SH-ALFA | 32,427 | 4,053 | 4,053 |

In the [CPU baseline](docs/section2-qwen-phi-2026-11-24.md), Qwen and Phi-4-mini both passed eight executable exercises. Phi used about 43% less memory and was faster. Qwen matched the task references more closely across all six specialists. We chose Qwen for adaptation and tested whether the extra similarity translated into working code.

### Two training runs

We froze the 4-bit NF4 base and trained rank-16 adapters with alpha 32 on seven projections. This updated 40.4 million parameters, about 0.53% of the model. One epoch used assistant-only loss, an effective batch of 16 and a cosine learning-rate schedule starting at 0.0002. The training stage tightened the limit to 1,024 tokens and capped each agent at 6,000 examples. The table above describes the available splits before that step.

| Run | Hardware | Examples | Time | Validation loss |
|---|---|---:|---:|---:|
| [V2, Transformers and PEFT](datasets/train-qlora.ipynb) | 2 × T4 | 23,498 | 5.95 h | 1.462 → 1.409 |
| [V3, Unsloth](datasets/train-qlora-unsloth.ipynb) | 1 × T4 | 21,132 | 5.95 h | 1.520 → 1.461 |

The training sets differ. Loss alone cannot isolate the effect of the training stack. We used the V3 checkpoint selected by validation loss and exported an 80.7 MB GGUF adapter for local use. The [training record](docs/section3-training-2026-11-23.md) describes the checkpoint and conversion.

### What improved and what regressed

![Base and V3 compared on coding tasks, generated suites and vulnerability detection](docs/report/figures/adaptation.png)

The [final notebook](datasets/final-benchmark.ipynb) evaluated the same NF4 base with and without V3 on Kaggle. The local GGUF runtime has separate speed measurements.

| Outcome | Base | V3 |
|---|---:|---:|
| HumanEval greedy pass@1, 164 problems | 88.4% | 57.3% |
| HumanEval pass@5, five samples | 93.9% | 82.3% |
| Sanitised MBPP pass@1, 257 problems | 82.1% | 72.8% |
| Fully passing generated suites | 15/50 | 36/50 |
| Line coverage | 91.7% | 87.6% |
| PrimeVul F1, 100 vulnerable and 100 fixed functions | .625 | .000 |

A suite can pass because it checks less. Coverage fell by 4.1 percentage points even as more suites passed. For code review, token F1 against reference comments rose from .047 to .354. In a separate local exercise with ten labelled diffs, neither route flagged a safe change, yet only the base model found the six bugs. This is why the application uses a task-specific policy.

The [full benchmark](docs/section11-final-benchmark-2026-11-28.md) also compares prompts and context. Adding format instructions cut output tokens roughly in half with greedy pass@1 of .884 versus .878. Reducing context saved 31% of prompt tokens at a cost of 2.4 percentage points.

## Repository search

![Vector, lexical and graph rankings feeding reciprocal rank fusion and the final context budget](docs/report/figures/retrieval.png)

Forge checks the project boundary, ignore rules, file eligibility and secret filters before indexing saved content. Tree-sitter identifies declarations in Python, JavaScript and TypeScript. Markdown headings form sections. Oversized regions split at up to 480 bytes, preserving UTF-8 characters. Content digests and occurrence numbers let the index reuse unchanged passages even when their line numbers move.

| Engine | Useful question | How the engine finds evidence |
|---|---|---|
| BM25Plus | Where does `countOpenTasks` occur? | Match identifiers, their parts, paths, symbols and text. |
| Vector | Where does the form choose a default urgency? | Compare 384-dimensional BGE-small-en-v1.5 embeddings in pgvector. The hybrid route applies a cosine threshold of 0.65. |
| Graph | Which test calls this helper? | Follow imports, definitions, calls and test relations, normally up to two hops and 30 nodes. |

Reciprocal rank fusion adds `1 / (60 + rank)` for each list containing a passage. A result at ranks two and four receives about .03175. A first-place result in just one list receives .01639. Forge merges overlapping spans, checks access and file freshness again, and counts tokens with the model's chat template. The compact selector permits six items and 60,000 characters before the token check. The default reservation for the answer is 2,048 tokens.

### Seven retrieval conditions

We labelled [100 questions](benchmarks/rag-study/questions.json) against two snapshots at `e7228cd4`. Ten questions were reserved for development. Scores below use 82 answerable evaluation questions. **Empty** counts how often a method returned no passages for the eight questions without supporting evidence. The study packed at most three complete passages into 320 excerpt tokens, a tighter budget than the live application.

![Recall before and after an identical prompt budget for each of seven search conditions](docs/report/figures/recall.png)

| Method | Recall@5 | Recall@10 | Precision@5 | MRR@10 | Packed recall | Empty | Median time |
|---|---:|---:|---:|---:|---:|---:|---:|
| No retrieval | 0% | 0% | 0% | .000 | 0% | 8/8 | 0 ms |
| Existing selector | 2.4% | 10.4% | 0.5% | .017 | 0% | 0/8 | 54.6 ms |
| BM25 | 62.8% | 70.5% | 14.6% | .555 | 54.9% | 3/8 | 126.9 ms |
| Vector | 58.9% | 63.8% | 14.1% | .456 | 45.7% | 6/8 | 24.3 ms |
| Graph | 26.6% | 35.8% | 6.6% | .278 | 24.4% | 0/8 | 272.5 ms |
| Vector + BM25 | 65.7% | 76.0% | 15.9% | .585 | **59.6%** | 3/8 | 152.5 ms |
| All three | **67.5%** | **76.6%** | **16.1%** | .577 | 53.5% | 0/8 | 433.8 ms |

Adding graph search gained 1.83 percentage points of Recall@5. The paired 95% bootstrap interval ran from −4.27 to +8.54 points. Packed recall fell by 6.10 points with an interval from −14.63 to +1.83. Both intervals include zero. The existing selector also excludes the open file, which holds evidence for 22 questions. These comparisons depend on the two repositories, the line labels and the available prompt space.

**Did better rankings improve answers?** We collected 35 real Qwen responses, five per condition, with the adapter disabled. BM25, the pair and all three engines each answered five questions correctly. Of four answers needing a citation, the first two methods supplied four valid references each and the three-engine method supplied two. All seven methods abstained on the one unanswerable question.

**Did the model write a useful test?** A separate experiment crossed retrieval off or on with V3 off or on for two inputs. All eight generated assertions failed in Docker. Qwen omitted the complete case-folded token even when the relevant function was present. This small experiment gives no basis for choosing one configuration over another. The [study record](benchmarks/rag-study/README.md) includes raw rankings, per-question scores, memory boundaries and rerun instructions.

## Runtime

The [November quantisation comparison](docs/section4-quantization-2026-11-17.md) measured native decode speed on a 16 GiB laptop. Q4_K_M reached 5.57 tokens/s with a 4.68 GB file. Q8_0 reached 3.27 tokens/s with 8.1 GB. Both passed the eight exercises. FP16 loaded, then generation was stopped under memory pressure. We have no completed FP16 result.

In the [December CPU batching experiment](docs/cpu-batching-20261225/README.md), a restored Qwen file had a different digest. We keep the series separate. Four parallel sequences increased aggregate decoding from 3.95 to 7.78 tokens/s. The entire batch took 15.28 seconds compared with 4.81 seconds for one sequence. Queue throughput and the wait for a single answer lead to different choices.

![Monitoring tab with request history and local execution measurements](docs/report/figures/monitor.png)

Monitoring records routing, tools, generation rounds, time to first token, visible output latency and resource use. This screenshot shows mixed development history. Use the [controlled latency runs](benchmarks/results/latency-final-20261125/README.md) for timings and the [telemetry record](docs/section10-llmops-2026-10-16.md) for measurement scope. Missing power or price inputs leave energy and cost unknown.

## Verification

Use the virtual environment from the installation steps. These checks cover the backend, frontend, production build and documentation.

```powershell
& $py -m pytest backend/tests -q
npm --prefix frontend test
npm --prefix frontend run build
& $py scripts/check-doc-links.py
```

To audit the retrieval comparison offline, start with a clean copy of the saved results. The scorer rewrites the JSON used by the **Research Results** view. An unchanged result produces an empty diff.

```powershell
& $py -m pytest backend/tests/test_rag_study.py -q
& $py scripts/score_rag.py
git diff -- frontend/src/ragStudy.json
```

A new experiment can overwrite measured files. Follow the [regeneration procedure](benchmarks/rag-study/README.md) in a separate checkout and preserve the original outputs for comparison.

| Symptom | First check |
|---|---|
| Editor opens but generation fails | Inspect `/api/model/status` and verify the model path. Use `.\scripts\check-model-export.ps1 -Path $launch.ModelPath` to inspect the export. |
| Index remains partial | Run the infrastructure check against the same database as the API. Restart after enabling pgvector, then index again. |
| A cited line has moved | Save the file and refresh the index. Clearing a project index removes its stored retrieval data and leaves source files in place. |
| Run tests is unavailable | Inspect `/api/sandbox/docker/readiness` and build the image for the selected language. |
| CI status is unknown | Check the repository allowlist, read access, remote commit and workflow run for that commit. |

For the complete methods, failure examples and discussion, read the [engineering report](docs/report/Forge.pdf). The [evidence index](docs/final-report.md) links each experiment to its underlying records. The [report build instructions](docs/report/README.md) explain how to reproduce the PDF.
