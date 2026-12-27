# Forge Local Engineering Studio

![Forge connects the editor to hybrid retrieval, local Qwen inference on CPU, six agents and approved test execution.](assets/readme/local-workspace.png)

Forge is a local AI workspace for software engineering. Ask a question about a repository, open the exact lines behind an answer, review a proposed test and run it in Docker after approval. A React and TypeScript editor connects to FastAPI, a PostgreSQL search index and Qwen2.5-Coder-7B-Instruct running on the CPU through llama.cpp.

[Engineering report (PDF)](rap/Forge.pdf) · [Retrieval study](#repository-search)

[Evaluator guide](#evaluator-guide) · [Run locally](#run-locally) · [Try the sample project](#walk-through-a-task) · [Architecture](#architecture) · [Training and evaluation](#training-and-evaluation) · [Repository search](#repository-search) · [Runtime](#runtime) · [Verification](#verification)

### Where to look

| What you want to do | What Forge provides |
|---|---|
| Ask about code | Hybrid repository search and clickable citations with file paths and line ranges |
| Review a change | Git diffs, static findings and six specialists selected according to the task |
| Check behaviour | Generated pytest or Vitest suites with approval and isolated Docker execution |
| Understand a response | Model route, retrieval metadata and per-request timings |

### Selected results

| Experiment | Result | Scope |
|---|---|---|
| Generated test suites | **15/50 to 36/50** fully passing with V3. Line coverage moved from 91.7% to 87.6%. | The same 50 correct Python implementations supplied to both routes. |
| Code review | **6/6** planted regressions found by the base model. All four safe diffs were left unflagged. | Ten labelled changes. Forge uses the base model for review. |
| Repository retrieval | **67.5% Recall@5** with three engines. **59.6% packed recall** with vector search and BM25. | Seven retrieval conditions, 82 answerable evaluation questions and a fixed prompt budget. |
| Refactoring | **8/8** functions passed the hidden tests. Non-blank lines went from 125 to 71. | Eight Python exercises with the original signatures preserved. |
| Execution controls | **Six Docker isolation probes passed.** | Network, privileges, read-only access, CPU, memory and process limits. |

## Evaluator guide

Forge explores three software-engineering questions on a small local model. We compare a quantised baseline with a trained adapter, evaluate how repository evidence reaches an answer, and verify what the workspace can execute after user approval.

| Question | How we tested it | What the results support |
|---|---|---|
| When is task-specific fine-tuning useful? | We compared the same base model before and after applying V3 on HumanEval, MBPP, generated suites and PrimeVul. We also reviewed ten labelled diffs. [Training and evaluation](#training-and-evaluation) | V3 increased the number of fully passing generated suites. The base model performed better on general coding and the labelled review exercise, which informs the per-agent routing policy. |
| Can search find evidence that fits in a model prompt? | We labelled 100 questions over two frozen source trees, held out 10 for development, and scored seven conditions at the ranking, prompt-packing and answer stages. [Repository search](#repository-search) | All three engines led Recall@5. Vector search with BM25 retained more labelled evidence under the study's 320-token excerpt budget. |
| What happens when Forge proposes a change or a test? | We exercised validation, explicit approval, Docker execution and a rerun against the intended implementation. The isolation checks covered six controls. [Architecture](#architecture) | The developer can inspect the proposal, approve the relevant action and check the resulting outcome against the source or the run output. |

### Review the project from GitHub

1. Inspect the workflow and the numerical results above. The project includes the [engineering report](rap/Forge.pdf), [training notebooks and source manifests](datasets/) and [saved retrieval artifacts](benchmarks/rag-study/).
2. Validate the published retrieval scores offline. Run the scorer and its tests from [Verification](#verification). This path requires Python and test dependencies. It uses saved evidence and does not require Qwen, Docker or PostgreSQL.
3. Review the application checks for the commit under evaluation. CI covers backend tests, the deterministic security smoke check, the starter dataset and documentation links, then frontend tests and the TypeScript production build. [CI workflow](.github/workflows/ci.yml)
4. To evaluate live behaviour, follow [Run locally](#run-locally) and [Walk through a task](#walk-through-a-task). Open the cited line in TaskForm and inspect a generated test before approving it. The sample contains a deliberate logic error so the review and execution steps have a concrete target.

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

Check for a 384-dimensional embedding and a successful database similarity query before indexing. Restart an already running API after changing its configuration.

### 3. Start the model, API and editor

Download the Q4_K_M base GGUF from the official Qwen repository and the Windows CPU build of llama.cpp b10999. The paths below are examples. The optional V3 adapter comes from the [Unsloth training notebook](datasets/train-qlora-unsloth.ipynb). Export the PEFT adapter as F16 GGUF with the llama.cpp conversion script from the same release and the matching Qwen2.5-Coder-7B-Instruct configuration and tokenizer. Omit LoraPath to use the base model throughout.

[Qwen GGUF files](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF) · [llama.cpp release](https://github.com/ggml-org/llama.cpp/releases/tag/b10999)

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

Open [the Forge editor](http://127.0.0.1:5173/). The API listens on port `8000` and the model on port `8080`.

| Check | Address |
|---|---|
| Backend responds | [API health](http://127.0.0.1:8000/api/health) |
| Qwen server is reachable | [Model status](http://127.0.0.1:8000/api/model/status) |
| Test runner is ready | [Docker readiness](http://127.0.0.1:8000/api/sandbox/docker/readiness) |
| API reference | [Interactive API docs](http://127.0.0.1:8000/docs) |

Low-memory mode serves one request at a time and leaves more RAM available for Docker. Restart the services to change these options.

### 4. Enable test execution

With Docker Desktop running, build the Python and Node images. The initial build needs network access. Generated tests subsequently run with networking disabled.

```powershell
& .\scripts\build-sandbox-images.ps1
& $py scripts/verify_restored_workspace.py
```

The verification script uses a temporary workspace and both Docker images. It can run without Qwen. When finished with Forge, use `.\scripts\stop-forge.ps1` to stop the local application services.

## Walk through a task

![Forge showing the sample TypeScript project, file explorer, editor and assistant](assets/readme/workspace.png)

### Check an answer against the repository

1. In Explorer, open [sample-frontend-app](sample-frontend-app) and select [TaskForm.tsx](sample-frontend-app/src/components/TaskForm.tsx). The screenshots use a separate copy named `task-board`.
2. Expand **Knowledge Base**, choose **Index** and wait for **Ready**. Our copy yielded 16 eligible files, 61 passages and 61 vectors. A different revision may give different counts.
3. Choose **Project** and ask the question below. **Current file** and **Files** narrow the scope. **Off** disables repository retrieval for the request.

> What is the initial priority in TaskForm? Give the value and the exact initialization line in one sentence.

![English chat showing Qwen's answer about the initial priority and its source links](assets/readme/answer.png)

Qwen identified `medium` on line 10. Clicking the first source selected lines 8–32. This gives us two distinct checks. The value must be correct and the cited range must contain the initialisation. The live walkthrough is separate from the scored five-question panel.

![The editor opens the cited lines in TaskForm.tsx](assets/readme/source.png)

### Find a bug the scanner missed

Open the sample's [task helpers](sample-frontend-app/src/examples/buggyTaskLogic.ts) and inspect `selectCompletedTasks` and `countOpenTasks`. The quality scan reported **zero findings across 12 files**. The first helper still selects open tasks and the second counts every task. Neither behaviour violates a syntax rule.

Give the helpers one completed task with ID `a` and one open task with ID `b`. Selecting the wrong task still returns a list of length one. An assertion on the returned ID catches the mistake.

```ts
expect(selectCompletedTasks(tasks).map(task => task.id)).toEqual(['a'])
expect(countOpenTasks(tasks)).toBe(1)
```

Use **Generate tests** and inspect the proposed pytest or Vitest code. Check the expected values before approving **Run tests**. Look at the first failing assertion in Output, review the proposed change and rerun the same test. The two assertions above are an example specification written for this walkthrough.

![Quality scan with the task helpers visible in the editor](assets/readme/quality.png)

## Architecture

![Request flow from the editor through FastAPI to local inference, project storage and isolated test execution](assets/readme/architecture.png)

The React and TypeScript editor sends a task and project identity to FastAPI. The backend resolves accessible files, prepares evidence and checks the rendered prompt against the running model's context window. Qwen2.5-Coder-7B-Instruct runs in llama.cpp on loopback. PostgreSQL stores workspace state and indexed passages. A separate execution path handles generated code.

| User action | Backend behaviour | Where to inspect it |
|---|---|---|
| Ask a question | Stream text as server-sent events. Save a completed assistant reply only after successful generation. | `/api/chat/stream` and saved conversations |
| Choose a specialist | LangGraph uses an explicit agent or asks the model to choose from six. Invalid decisions stop the request. | [Workflow](backend/app/agent_workflow.py) |
| Attach evidence | Resolve local imports, gather eligible excerpts and optionally read up to three configured sources over MCP. | [Context selection](backend/app/context_selection.py) |
| Review a change | Inspect Git status, diff and history. Verify cited lines against the diff. | `/api/git/inspect` and [review cases](scripts/evaluate_review_local.py) |
| Run a generated test | Check approval and Docker readiness, execute a temporary suite and collect results. | `/api/tests/validate` |
| Prepare delivery | Discover checks, inspect quality and security findings, then draft a deployment plan. | `/api/ci/plan` and `/api/deploy/plan` |

The selection step sees the task. Source excerpts go to the chosen specialist. In the two-item team experiment, passing earlier findings between agents took 1.7–5.2 times as long and consumed roughly three to four times as many prompt tokens. We saw no measurable quality gain in that small sample.

### From a selected file to a project-aware answer

The sample's `TaskForm.tsx` declares the initial value of `priority`. Its [type definition](sample-frontend-app/src/types.ts) lists the legal values. Asking for the default and asking which priorities are allowed sound similar, yet the answers come from different declarations. The import collector follows the relationship between the component and its type file.

- **Python** supports common absolute and relative imports, aliases and package initialisers. Standalone backend requests use the Python abstract syntax tree.
- **JavaScript and TypeScript** support local imports, directory indexes and common project aliases. The editor reads literal and single-wildcard mappings from the applicable project configuration.
- **Selection order** gives direct dependencies priority over deeper ones. The collector bounds the search to 12 files and 100,000 characters overall. The server checks the rendered prompt with the model tokenizer.

### What survives a retry?

The [saved conversation service](backend/app/workspace_api.py) derives a stable answer ID from the request ID. A browser retry can recover the completed result in the same conversation. For an action that created a file, this avoids writing a second copy. If the stored retrieval evidence has become stale, Forge asks for a new request.

A project-wide answer may contain text from several files. When the developer narrows the scope, earlier assistant messages carrying retrieval metadata are excluded from the short history. The service keeps up to four messages and 2,000 characters of eligible history. The past conversation remains visible without silently extending the new search scope.

The [action selector](backend/app/workspace_actions.py) distinguishes an example of a release note from a request to create one. It returns either `reply` or `file_changes`. The application validates the proposed path, content and operation. It can accept a JSON object wrapped in a Markdown fence or containing literal line breaks in a source string, a practical improvement identified during live editor checks.

### What happens when an answer reaches the token limit?

The [generation client](backend/app/inference.py) checks the server's finish reason. On a length stop it sends the exact partial assistant message back to llama.cpp for continuation. This preserves indentation and partial JSON strings. The server budget is checked again because the preceding output now occupies input space. Forge limits each logical answer to four rounds, 8,192 cumulative output tokens and 100,000 characters. A generation trace records the individual rounds.

![The English Agents panel and manual specialist selection](assets/readme/agents.png)

### Which requests use the adapter?

| Route | With V3 loaded | Reason |
|---|---|---|
| Debugging, test generation, documentation, DevOps | V3 at scale 1 | Better task format or reference overlap in the held-out checks |
| Code review | Base | Six planted defects found by the base model and zero by V3 |
| Code analysis | Base | V3 failed to recover useful vulnerability recall |
| Ordinary chat and direct `/api/tests/generate` | Base | These requests use a separate path from the six specialists |

The [routing policy](backend/app/model_adapters.py) keeps one base model in memory. A loaded adapter can be disabled for a particular request. Check the reported model and adapter before comparing outputs.

### What can change the machine?

![Approval, Docker isolation and review of a proposed repair](assets/readme/execution.png)

- **Saved chat can create new files.** A request for new files can be applied automatically after validation if the proposal passes the safety checks. Existing files and flagged changes require review. The exact-match edit tool also records a backup and rejects ambiguous replacements.
- **Generated tests require approval and Docker.** The runner uses UID 65534, a read-only project and root filesystem, private temporary storage, no network, dropped capabilities and resource limits. Missing dependencies require a reviewed image. There is no automatic fallback to host execution.
- **The terminal and legacy host runner have different protections.** Use them only with trusted projects. The container isolation claims apply to the Docker path.
- **Repository text is untrusted.** A comment, retrieved document or tool result cannot approve an action. In 15 synthetic probes, V3 lost one refusal. Forge screens destructive command patterns and redacts sensitive output. A pattern filter can still miss a dangerous suggestion.

The Docker record covers six isolation checks. The end-to-end record follows approval, a repair and a rerun against a real checkout, including a Windows line-ending issue found during the exercise.

### How TypeScript tests reach Docker

A developer selects a test kind and file. The [generation endpoint](backend/app/llm_client.py) requests a JSON object with separate code and explanation fields. The TypeScript unit prompt calls for a short Vitest case, a sibling import of the supplied implementation and a minimal fixture. The direct endpoint initially allocates 1,024 tokens for TypeScript unit tests, 768 for Python units and 4,096 for the other test kinds.

The TypeScript parser checks the result. A syntax error sends the first compiler diagnostic back to Qwen for one fresh generation from the original source. If the replacement still fails to parse, the interface reports the error. A valid candidate is presented for review. Only an approved run can check its assertions against the actual implementation.

| Test kind | Behaviour examined in the Python and TypeScript cases |
|---|---|
| Unit | A clamp function respects both limits. |
| Integration | Catalogue and checkout components agree on the purchase. |
| API | A real HTTP handler doubles the supplied value. |
| Regression | Slug conversion preserves the intended behaviour after a known defect. |

The [eight development cases](evaluation/section6/cases.json) compare a correct version with an intentionally faulty implementation and an independent mutation. Seven cases met the acceptance conditions after development and repairs. A dependency or import error earns no credit for detecting a bug. This measurement includes repairs and is distinct from the 50-suite generation benchmark.

The isolation study also explains a practical Vitest issue. Vite needs a writable place to bundle its configuration. Forge supplies a private 32 MiB cache alongside 64 MiB of temporary storage and keeps the project read-only inside the container. The study checked cleanup after a timeout, an output overflow and cancellation.

### From a warning to a verified change

The quality study compared static tools and Qwen on twelve labelled examples. When both rule and line had to match, static tools reached 80% F1 and the model reached 25%. Scoring the same model outputs by category alone gave 87.5% F1. The difference explains why Forge validates source references before treating them as navigation targets.

A separate set of four proposed security repairs used independent behaviour checks in Docker. All four original cases triggered the expected failure and the four reference implementations passed. Three model repairs met the same criteria. The remaining proposal retained the original path behaviour and the independent check rejected it.

In the refactoring exercise, eight functions went from 39 decision points to 19 and mean maximum nesting fell from 2.75 to 1.62. All eight passed the hidden tests. Reading the changes also revealed that `merge_intervals` modified its input in place. That observation distinguishes a correct return value from preservation of the caller's state.

### External sources and CI

Inference and repository search run locally. Model downloads, image builds and optional remote connectors can use the network. The MCP integration provides read-only document, GitHub and database sources. Database reads use configured tables and columns. The caller cannot submit arbitrary SQL. Inspect `GET /api/connectors` and the [configuration template](backend/.env.example) before attaching evidence. A configured connector may still be unreachable.

For private GitHub CI reads, allow the repository in `FORGE_GITHUB_REPOSITORIES` and provide `FORGE_GITHUB_TOKEN` or a local `gh auth login`. Match the workflow result to the current commit. The [standard workflow](.github/workflows/ci.yml) runs application checks. The [optional AI review](.github/workflows/ai-review.yml) requires a separately configured trusted runner. A local plan alone gives no evidence of a successful GitHub run.

### Checking the revision and planning deployment

The CI binding exercise looked up a real workflow run. With the expected repository, commit, workflow path and run ID, the panel displayed success and three artifacts. Changing the requested commit withheld the conclusion and artifacts. A repository outside the allowlist stopped the lookup before a network request. The frontend also discards results for a selection that has since changed.

The deployment exercise used three project shapes. A Node web application produced test, build and Docker suggestions. A Python service produced container and Compose options. A library containing only packaging metadata yielded no deployment target. The plans document why a command applies and leave actual publication to the operator.

## Training and evaluation

![Six datasets supplied 21,132 training examples for V3. Fully passing generated test suites rose from 15 to 36 out of 50.](assets/readme/training-pipeline.png)

### Data and model selection

We prepared a system, user and assistant message for each training record. Preparation removed exact duplicates and dropped records longer than 2,048 tokens. Repository grouping was used where available. The [dataset manifests and notebooks](datasets/) identify each source and document the preparation. TestGenEval code has a non-commercial restriction.

| Specialist | Source | Training | Validation | Test |
|---|---|---:|---:|---:|
| Debugging | SWE-Gym | 1,142 | 155 | 134 |
| Code review | github-codereview | 186,931 | 23,367 | 23,366 |
| Code analysis | PrimeVul, rebuilt split | 4,936 | 572 | 874 |
| Test generation | TestGenEval | 1,338 | 167 | 167 |
| Documentation | CodeSearchNet, Python | 4,776 | 597 | 597 |
| DevOps | NL2SH-ALFA | 32,427 | 4,053 | 4,053 |

In the CPU baseline, Qwen and Phi-4-mini both passed eight executable exercises. Phi used about 43% less memory and was faster. Qwen matched the task references more closely across all six specialists. We chose Qwen for adaptation and tested whether the extra similarity translated into working code.

### How the six corpora became one training mix

The prepared training partitions totalled 231,550 records. Human review comments made up 80.7% of that pool. After applying the length rule and per-task cap, review contributed 28.4% of V3's 21,132 examples. The change preserved room for documentation, analysis and the other specialist formats. The percentages count examples. Long answers can still contribute more assistant tokens than short answers.

![Shares of prepared training examples and examples used in V3 across six tasks](assets/readme/mix.png)

| Task | Training transformation | V3 examples |
|---|---|---:|
| Debugging | Pair the issue and repository with the upstream patch in unified diff form. | 437 |
| Review | Pair a file path and diff hunk with a human comment, including clean changes. | 6,000 |
| Analysis | Keep the function, weakness description and repair direction together. Separate projects from the official test split. | 3,634 |
| Tests | Pair source with its real test file and retain complete targets. | 360 |
| Documentation | Remove the original docstring before asking the model to describe the function. | 4,701 |
| DevOps | Map a natural-language request to one Bash command and check its syntax without running it. | 6,000 |

Each preparation notebook produces a split manifest. The dataset audit also used 128 MinHash permutations with a Jaccard threshold of 0.8. The audit found no flagged near-duplicate among the evaluated items.

### Two training runs

![From six task datasets through QLoRA to evaluation and local adapter deployment](assets/readme/training.png)

We froze the 4-bit NF4 base and trained rank-16 adapters with alpha 32 on seven projections. This updated 40.4 million parameters, about 0.53% of the model. One epoch used assistant-only loss, an effective batch of 16 and a cosine learning-rate schedule starting at 0.0002. The training stage tightened the limit to 1,024 tokens and capped each agent at 6,000 examples. The table above describes the available splits before that step.

| Run | Hardware | Examples | Time | Validation loss |
|---|---|---:|---:|---:|
| [V2, Transformers and PEFT](datasets/train-qlora.ipynb) | 2 × T4 | 23,498 | 5.95 h | 1.462 → 1.409 |
| [V3, Unsloth](datasets/train-qlora-unsloth.ipynb) | 1 × T4 | 21,132 | 5.95 h | 1.520 → 1.461 |

The training sets differ. Loss alone cannot isolate the effect of the training stack. We used the V3 checkpoint selected by validation loss and exported an 80.7 MB GGUF adapter for local use.

### From a notebook checkpoint to a local adapter

The exported adapter has **392 tensors**. Each of 28 layers contributes two low-rank matrices for each of seven projections. The [artifact inspector](backend/app/model_artifact.py) distinguishes a complete model, a GGUF adapter and a training checkpoint.

The integration test found a subtle runtime issue. With llama.cpp b10999 the loaded adapter could remain active even after launch with the delayed-application option. Forge resets the global scale and sends an explicit selection with each request. That check keeps the review and test-generation routes distinguishable on the same local server.

### How the benchmarks shaped the routing policy

![Base and V3 compared on coding tasks, generated suites and vulnerability detection](assets/readme/adaptation.png)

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

The full benchmark also compares prompts and context. Adding format instructions cut output tokens roughly in half with greedy pass@1 of .884 versus .878. Reducing context saved 31% of prompt tokens at a cost of 2.4 percentage points.

## Repository search

![Vector, lexical and graph rankings feeding reciprocal rank fusion and the final context budget](assets/readme/retrieval.png)

Forge checks the project boundary, ignore rules, file eligibility and secret filters before indexing saved content. Tree-sitter identifies declarations in Python, JavaScript and TypeScript. Markdown headings form sections. Oversized regions split at up to 480 bytes, preserving UTF-8 characters. Content digests and occurrence numbers let the index reuse unchanged passages even when their line numbers move.

| Engine | Useful question | How the engine finds evidence |
|---|---|---|
| BM25Plus | Where does `countOpenTasks` occur? | Match identifiers, their parts, paths, symbols and text. |
| Vector | Where does the form choose a default urgency? | Compare 384-dimensional BGE-small-en-v1.5 embeddings in pgvector. The hybrid route applies a cosine threshold of 0.65. |
| Graph | Which test calls this helper? | Follow imports, definitions, calls and test relations, normally up to two hops and 30 nodes. |

Reciprocal rank fusion adds `1 / (60 + rank)` for each list containing a passage. A result at ranks two and four receives about .03175. A first-place result in just one list receives .01639. Forge merges overlapping spans, checks access and file freshness again, and counts tokens with the model's chat template. The compact selector permits six items and 60,000 characters before the token check. The default reservation for the answer is 2,048 tokens.

### How we measure retrieval and answer quality

Gold evidence identifies a file and a line range. A matching passage must overlap that range in the same file. An answer may rely on more than one evidence range, so the study distinguishes finding one supporting passage from recovering every labelled passage.

| Measure | What a reviewer is checking |
|---|---|
| Recall@5 and Recall@10 | The share of the question's gold evidence found in the first five or ten candidates. |
| Precision@5 | How many of the five rank positions contain evidence hits under the scorer's matching rule. |
| MRR@10 | How early the first evidence hit appears. A match at rank 1 scores 1, rank 2 scores 0.5, and a question with no match in the first ten scores 0. |
| Packed recall | The share of gold evidence still present after packing up to three complete passages into 320 excerpt tokens. |
| Answer and citation scores | The value or identifier in the model response and the validity of the cited passage are checked separately. A correct answer with a link to the wrong lines gets no grounded-answer credit. |

Reviewers can inspect the [labelled questions](benchmarks/rag-study/questions.json), [raw rankings](benchmarks/rag-study/rankings.jsonl), [saved Qwen responses](benchmarks/rag-study/qa.jsonl) and [scoring implementation](scripts/score_rag.py).

### Reading a search result from the inside

The [tokenizer](backend/app/rag_terms.py) retains the whole case-folded identifier alongside its parts. A search for `readUserID` can match `readuserid`, `read`, `user` and `id`. A query for `TaskForm.tsx` keeps the filename as well as the component name, its parts and extension. Matching an exact name and matching a remembered fragment can therefore reach the same chunk.

The [graph traversal](backend/app/rag_graph_search.py) selects starting nodes from exact symbols, labels, paths and the active file. It follows incoming and outgoing relationships in breadth-first order. Test neighbours receive priority within an expansion. Unresolved targets are recorded separately so they cannot displace resolved evidence. A declaration line links each result to a passage that the lexical and vector engines can identify too.

![Index ready in the English Knowledge Base panel](assets/readme/index.png)

The [recorded refresh](benchmarks/rag-study/index.json) built 286 passages for the selected Forge modules in 28.78 seconds after the encoder was loaded. A single controlled edit re-embedded one passage in a 218 ms refresh. The sample application produced 61 passages in 6.45 seconds and its edit re-embedded two in 190 ms. These measurements isolate the cost of indexing from model generation.

### Seven retrieval conditions

We labelled [100 questions](benchmarks/rag-study/questions.json) against two snapshots at `e7228cd4`. Ten questions were reserved for development. Scores below use 82 answerable evaluation questions. **Empty** counts how often a method returned no passages for the eight questions without supporting evidence. The study packed at most three complete passages into 320 excerpt tokens, a tighter budget than the live application.

![Recall before and after an identical prompt budget for each of seven search conditions](assets/readme/recall.png)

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

**How were generated assertions verified?** A separate experiment crossed retrieval off or on with V3 off or on for two inputs. The Docker runner caught the same error in all eight generated assertions. Each expected list omitted the case-folded whole identifier. The four configurations each scored zero out of two on this property. The [saved results](benchmarks/rag-study/) include ranked passages, scored answers and measured runs.

### What changes with the question?

![Two-engine and three-engine recall at five by question family](assets/readme/families.png)

For the 32 name questions, adding graph evidence brought Recall@5 from 90.6% to 100%. For 31 meaning questions the pair reached 41.9% and all three reached 38.7%. For 19 relationship questions the corresponding figures were 62.3% and 59.6%. The mix of question types explains how the best overall ranking can differ from the best result for a specific task.

One question asked which handler the parent passes to a child. The model correctly named `toggleTask`, then cited its definition. The labelled evidence was the binding in `App.tsx`. Keeping separate scores for the value, citation and combined answer makes this distinction visible in the [saved responses](benchmarks/rag-study/qa.jsonl).

![Research Results showing the seven conditions and answer-level comparison](assets/readme/research.png)

## Runtime

The November quantisation comparison measured native decode speed on a 16 GiB laptop. Q4_K_M reached 5.57 tokens/s with a 4.68 GB file. Q8_0 reached 3.27 tokens/s with 8.1 GB. Both passed the eight exercises. FP16 loaded, then generation was stopped under memory pressure. We have no completed FP16 result.

In the December CPU batching experiment, a restored Qwen file had a different digest. We keep the series separate. Four parallel sequences increased aggregate decoding from 3.95 to 7.78 tokens/s. The entire batch took 15.28 seconds compared with 4.81 seconds for one sequence. Queue throughput and the wait for a single answer lead to different choices.

![Monitoring tab with request history and local execution measurements](assets/readme/monitor.png)

Monitoring records routing, tools, generation rounds, time to first token, visible output latency and resource use. See the controlled latency measurements below. Missing power or price inputs leave energy and cost unknown.

### Streaming latency and experiment identity

The controlled local run used the same five prompts, three warm rounds, one cold request per route and exactly 128 output tokens per request. All 32 requests completed. The table reports warm means except for peak memory.

| Measurement | Base | V3 |
|---|---:|---:|
| Time to first token | 6.64 s | 7.23 s |
| Time for 128 output tokens | 33.2 s | 40.3 s |
| Prefill | 14.0 tokens/s | 13.0 tokens/s |
| Decode | 4.78 tokens/s | 3.91 tokens/s |
| Peak resident memory | 7.89 GB | 7.68 GB |

On the base route about 26.6 seconds of output followed the first token. Streaming makes that time available for reading. A developer who needs a complete generated file still depends on the total time.

The [experiment manifest](backend/app/experiment_manifest.py) associates model, dataset, prompt, inference settings, runtime and environment evidence with a stable identifier. The November and December Qwen digests start with `509287f7` and `60e05f21` respectively. Tracking both explains why timings from those files are presented as separate series.

### From training to the running workspace

![Preparing the six datasets, training V3 on a Kaggle T4 and evaluating generated tests.](assets/readme/training-overview.png)

The 231,550 prepared training records already reflect deduplication. The 1,024-token limit and the cap of 6,000 examples per task selected 21,132 examples for V3.

![Forge connects repository search, Qwen, the specialist agents and approved tests.](assets/readme/workspace-flow.png)

The GPU represents the Kaggle training stage. In the local workspace, llama.cpp runs Qwen on the CPU and applies the exported adapter according to the selected task.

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

### Reproduce the retrieval study

For a fresh measurement use a separate checkout and set `FORGE_RAG_SNAPSHOT_REPO`
to a private clone containing the original study commit `e7228cd43519881e0c131ace3ea1f5242a7349c1`.
That snapshot includes two sample Markdown files removed from the published
repository. The offline scorer above uses only the saved results.
Install backend requirements and frontend dependencies, configure backend/.env
for a local Forge PostgreSQL database with pgvector enabled, and prepare the Python
sandbox with `scripts/build-sandbox-images.ps1`. The index runner uses temporary
projects inside rolled-back transactions after normal schema initialization.

```powershell
python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
python scripts/rag_infrastructure.py download
python scripts/rag_infrastructure.py check
```

Use llama.cpp b10999 in a separate terminal, setting the model and adapter paths
to the local Qwen2.5-Coder-7B-Instruct Q4_K_M and forge-lora-v3-f16 GGUF files.

```powershell
llama-server -m $model -c 4096 -t 8 --host 127.0.0.1 --port 8080 --no-repack --cache-ram 0 --parallel 1 --lora $adapter --lora-init-without-apply
```

The generation script checks the model, adapter and context size. Temperature is
zero, seed 42, with 24 output tokens for answers and 48 for assertions. Prompt
templates and per-request scales are in `scripts/rag_generation.py`. The following
commands overwrite measured artifacts in that checkout. Omit `--fresh` only to
resume an interrupted stage with unchanged prompts and settings.
Request hashes bind each row to its reconstructed prompt, scale, generation
settings, output cap and source revision. They were computed after matching the
original run to the final prompts. New runs compute them before generation.

```powershell
python scripts/evaluate_rag.py
python scripts/rag_memory.py
python scripts/rag_generation.py base --fresh
python scripts/rag_generation.py tests --fresh
python scripts/rag_generation.py qa --fresh
python scripts/score_rag.py
```

| Symptom | First check |
|---|---|
| Editor opens but generation fails | Inspect `/api/model/status` and verify the model path. Use `.\scripts\check-model-export.ps1 -Path $launch.ModelPath` to inspect the export. |
| Index remains partial | Run the infrastructure check against the same database as the API. Restart after enabling pgvector, then index again. |
| A cited line has moved | Save the file and refresh the index. Clearing a project index removes its stored retrieval data and leaves source files in place. |
| Run tests is unavailable | Inspect `/api/sandbox/docker/readiness` and build the image for the selected language. |
| CI status is unknown | Check the repository allowlist, read access, remote commit and workflow run for that commit. |

## Research and reproducibility

The 62-page engineering report follows the research questions from prior work and system design through source processing, experiments and conclusions. The linked records below let readers inspect the notebooks, test cases and scoring code behind the results. [Read the report](rap/Forge.pdf)

| Topic | Evidence and entry point |
|---|---|
| Training | [QLoRA notebook](datasets/train-qlora.ipynb) · [V3 Unsloth notebook](datasets/train-qlora-unsloth.ipynb) |
| Model evaluation | [Final benchmark notebook](datasets/final-benchmark.ipynb) |
| Repository retrieval | [Saved runs](benchmarks/rag-study/) · [Regeneration](#reproduce-the-retrieval-study) · [Evaluator](scripts/evaluate_rag.py) · [Scorer](scripts/score_rag.py) |
| Docker test execution | [Test cases](evaluation/section6/cases.json) |

## Bibliography

The numbering matches the engineering report. Each note identifies how the source informs Forge and points to the corresponding implementation or experiment. [Annotated references in the report](rap/Forge.pdf)

### Models, training and benchmarks

| Ref. | Source | How Forge uses it |
|---:|---|---|
| 1 | [Hui et al., Qwen2.5-Coder Technical Report (2024)](https://arxiv.org/abs/2409.12186) | We selected Qwen2.5-Coder-7B-Instruct as the shared base for all six agents. Table 16 provides published 7B and 32B comparisons. Our own local comparison uses the quantised 7B export and identical CPU conditions for both baselines. [Model selection](#data-and-model-selection) |
| 2 | [Microsoft Research, Phi-4-Mini Technical Report (2025)](https://arxiv.org/abs/2503.01743) | Phi-4-Mini is the smaller baseline. Both models passed the eight execution exercises. The comparison also measures memory usage and how closely each model's outputs agree with the specialist references. [Model selection](#data-and-model-selection) |
| 9 | [Hu et al., LoRA (2022)](https://arxiv.org/abs/2106.09685) | The learned update uses two low-rank matrices per target projection. V3 exports the resulting adapter separately as GGUF. The local server uses the selected adapter scale for each request. [Adapter policy](backend/app/model_adapters.py) |
| 10 | [Dettmers et al., QLoRA (2023)](https://arxiv.org/abs/2305.14314) | The Kaggle runs keep the 4-bit NF4 base frozen and optimise the adapter. Forge's V3 uses rank 16 and covers seven projections per layer. [V3 notebook](datasets/train-qlora-unsloth.ipynb) |
| 11 | [Chen et al., HumanEval (2021)](https://arxiv.org/abs/2107.03374) | We run tests against generated Python completions over 164 tasks, and compare greedy pass@1 and five-sample pass@5. This measures how well V3 retains general coding ability. [Final benchmark](datasets/final-benchmark.ipynb) |
| 12 | [Austin et al., MBPP (2021)](https://arxiv.org/abs/2108.07732) | We use 257 sanitised Python problems as a second executable benchmark. The table reports greedy pass@1 on the split used in this project. [Benchmark results](#how-the-benchmarks-shaped-the-routing-policy) |
| 13 | [ggml-org, llama.cpp b10999](https://github.com/ggml-org/llama.cpp/releases/tag/b10999) | We serve the GGUF base on the local CPU and load the optional V3 adapter. The app checks the model server and selects the adapter explicitly, so one model server supports multiple task routes. [Local launcher](scripts/start-forge.ps1) |

### Data for the six specialists

| Ref. | Source | How Forge turns the data into a task |
|---:|---|---|
| 3 | [Pan et al., SWE-Gym (2025)](https://arxiv.org/abs/2412.21139) | The debugging task uses a repository identifier and issue as context, with an upstream patch as the target. That gives the model examples of what to repair and how to express the change. [Preparation notebook](datasets/debugging/prepare-debugging.ipynb) |
| 4 | [Takizawa, github-codereview](https://huggingface.co/datasets/ronantakizawa/github-codereview) | The review task uses changed lines and comments. Clean changes help represent when a diff can pass without a finding. The application still routes reviews to the base model, following the labelled regression exercise. [Preparation notebook](datasets/code-review/prepare-code-review.ipynb) |
| 5 | [Ding et al., PrimeVul (2024)](https://arxiv.org/abs/2403.18624) | We rebuilt the analysis corpus from vulnerable and repaired C/C++ functions. Held-out projects are separated from training. The final comparison uses 100 vulnerable and 100 fixed functions and reports F1. [Dataset builder](datasets/code-analysis/build_from_primevul.py) |
| 6 | [Jain, Synnaeve and Rozière, TestGenEval (2024)](https://arxiv.org/abs/2410.00752) | Source files and their real tests establish the desired test output during training. Forge also runs a separate experiment where both routes generate tests for the same 50 correct implementations. [Preparation notebook](datasets/test-generation/prepare-test-generation.ipynb) |
| 7 | [Husain et al., CodeSearchNet (2019)](https://arxiv.org/abs/1909.09436) | We use the Python subset. For the documentation task, the input is the function with its original docstring removed, and that docstring becomes the target. [Preparation notebook](datasets/documentation/prepare-documentation.ipynb) |
| 8 | [Westenfelder, NL2SH-ALFA](https://huggingface.co/datasets/westenfelder/NL2SH-ALFA) | A natural-language request maps to one Bash command. Syntax checking filters the examples while keeping the training-data preparation free from command execution. [Preparation notebook](datasets/devops/prepare-devops.ipynb) |

### Retrieval and execution

| Ref. | Source | How Forge uses it |
|---:|---|---|
| 14 | [Lewis et al., Retrieval-Augmented Generation (2020)](https://arxiv.org/abs/2005.11401) | Forge retrieves code passages at request time and supplies them to Qwen with the question. Source links carry file and line information so the developer can inspect the evidence. [Ask a repository question](#check-an-answer-against-the-repository) |
| 15 | [Robertson and Zaragoza, BM25 and Beyond (2009)](https://doi.org/10.1561/1500000019) | Lexical scoring uses term frequency and length normalisation. It helps exact symbols and paths compete with passages that discuss a similar concept but lack the identifier. [Lexical retrieval](backend/app/rag_bm25.py) |
| 16 | [Lv and Zhai, Lower-Bounding Term Frequency Normalization (2011)](https://doi.org/10.1145/2063576.2063584) | Forge uses BM25Plus with a zero offset in its lexical engine. The normaliser retains full identifiers and their constituent terms before scoring. [Term normalisation](backend/app/rag_terms.py) |
| 17 | [BAAI, BGE-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) | The locally pinned encoder maps questions and code passages to 384-dimensional embeddings for semantic retrieval. [Encoder and artifact checks](backend/app/rag_embeddings.py) |
| 18 | [pgvector](https://github.com/pgvector/pgvector) | PostgreSQL stores passage embeddings and returns candidates by cosine similarity. The hybrid route applies a 0.65 similarity threshold. [Vector retrieval](backend/app/rag_vector.py) |
| 19 | [Cormack, Clarke and Büttcher, Reciprocal Rank Fusion (2009)](https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf) | Forge adds rank contributions from BM25, vector and graph, with an offset of 60. We then check how many reference passages fit in a fixed prompt budget. [Fusion implementation](backend/app/rag_hybrid.py) |
| 20 | [Model Context Protocol Python SDK](https://github.com/modelcontextprotocol/python-sdk) | The MCP client/server path reads evidence from configured sources. Repo documents, GitHub data and database rows are treated as context, with connector permissions and input validation on the application side. [MCP server](backend/app/mcp_server.py) |
| 21 | [Docker CLI reference for container execution](https://docs.docker.com/reference/cli/docker/container/run/) | Forge's generated-test runner uses a read-only workspace and root filesystem, disabled networking and resource limits. The output is tied to the approved run. [Docker runner](backend/app/docker_sandbox.py) |
