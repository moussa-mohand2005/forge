# Forge Local Engineering Studio

**Explore a codebase, review changes and run generated tests from one local workspace.**

[Quickstart](#run-locally) · [Sample project](#walk-through-a-task) · [API](#api-reference) · [Engineering report (PDF)](rap/Forge.pdf) · [GitHub Actions](https://github.com/moussa-mohand2005/forge/actions/workflows/ci.yml)

![Forge connects the editor to hybrid retrieval, local Qwen inference on CPU, six agents and approved test execution.](assets/readme/local-workspace.png)

Forge brings a code editor, repository search and six AI specialists into the same workflow. Open a folder, ask where a behaviour comes from and follow the answer to the relevant lines. When a change needs a regression test, inspect the proposed assertions, approve an isolated Docker run and use the result to guide the fix.

Qwen2.5-Coder-7B-Instruct runs on the local CPU through llama.cpp. PostgreSQL holds project history and the search index. Once the models and sandbox images are installed, the core workflow runs locally. Connections to GitHub and other external sources are opt-in.

## Documentation

| Area | Guides |
|---|---|
| Getting started | [Installation](#run-locally) · [Configuration](#configuration) · [First workflow](#walk-through-a-task) · [Troubleshooting](#troubleshooting) |
| Workspace | [Editor and panels](#workspace-guide) · [Six specialists](#specialist-agents) · [Repository search](#repository-search) · [Test execution](#test-execution-and-safety) |
| Integration | [Architecture](#architecture) · [API examples](#api-reference) · [Connectors and CI](#integrations-and-delivery) · [Repository layout](#repository-layout) |
| Models and performance | [Datasets and QLoRA](#training-and-evaluation) · [Model benchmarks](#how-the-benchmarks-shaped-the-routing-policy) · [Retrieval benchmarks](#seven-retrieval-conditions) · [CPU performance](#runtime) |
| Development | [Verification](#verification) · [Reproducibility](#reproduce-the-retrieval-study) · [References](#bibliography) |

## Engineering highlights

| Experiment | Result | Scope |
|---|---|---|
| Generated test suites | **15/50 to 36/50** fully passing with V3. Line coverage moved from 91.7% to 87.6%. | The same 50 correct Python implementations supplied to both routes. |
| Code review | **6/6** planted regressions found by the base model. All four safe diffs were left unflagged. | Ten labelled changes. Forge uses the base model for review. |
| Repository retrieval | **67.5% Recall@5** with three engines. **59.6% packed recall** with vector search and BM25. | Seven retrieval conditions, 82 answerable evaluation questions and a fixed prompt budget. |
| Refactoring | **8/8** functions passed the hidden tests. Non-blank lines went from 125 to 71. | Eight Python exercises with the original signatures preserved. |
| Execution controls | **Six Docker isolation probes passed.** | Network, privileges, read-only access, CPU, memory and process limits. |

The [model routing policy](backend/app/model_adapters.py) reflects these results. The test-generation specialist uses V3 when loaded. Code review keeps the base model. Search records both the candidates each engine found and the evidence that fit into Qwen's prompt.

## Run locally

The reference setup uses Windows and PowerShell 7. The [launcher](scripts/start-forge.ps1) starts Qwen, the API and the editor on the loopback interface. PostgreSQL runs as a separate service.

| Component | Reference setup | Purpose |
|---|---|---|
| Development tools | Git, Python 3.13, Node.js 22 and npm | Backend, frontend and TypeScript analysis |
| Storage | PostgreSQL with pgvector | Projects, conversations, source passages and vectors |
| Inference | llama.cpp `b10999` and Qwen2.5-Coder-7B-Instruct Q4_K_M | Local generation on CPU with a 4.68 GB model file |
| Search | BGE-small-en-v1.5, INT8 ONNX | Local 384-dimensional embeddings |
| Test execution | Docker Desktop with Linux containers | Python and TypeScript test environments |
| Specialist adaptation | Forge V3 F16 GGUF, 80.7 MB | Per-agent LoRA selection on the same base model |

The [CPU measurements](#runtime) include a 16 GiB laptop. The quickstart uses a 4,096-token context and one inference slot to leave memory for the editor and Docker.

From a new checkout, run the following commands in one PowerShell session. If the repository is already open, start at step 1 in its root directory.

```powershell
git clone https://github.com/moussa-mohand2005/forge.git
Set-Location forge
```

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

Create the local database once with `createdb -U postgres forg`. Set `FORGE_DATABASE_URL` in `backend/.env` to a connection URL for a role that can create the Forge schema and its tables. On the first database connection, Forge applies the [ordered SQL migrations](backend/app/migrations/) under a PostgreSQL advisory lock.

### 2. Prepare repository search

Install pgvector for the running PostgreSQL version. The first command below fetches the pinned English embedding model. The second enables the extension in the configured database. If the application role cannot do that, have a database administrator run `CREATE EXTENSION IF NOT EXISTS vector` in `forg` and proceed to the check.

```powershell
& $py scripts/rag_infrastructure.py download
& $py scripts/rag_infrastructure.py enable
& $py scripts/rag_infrastructure.py check
```

The [download command](scripts/rag_infrastructure.py) verifies the tokenizer and ONNX weights against the [pinned SHA-256 digests](backend/app/rag_embeddings.py). The check encodes three documents and a query, then repeats the nearest-neighbour lookup in a temporary pgvector table. Look for `dimensions` equal to `384` and `top_document` equal to `Open a repository and read its Git history.`

### 3. Start the model, API and editor

Download the [Qwen Q4_K_M GGUF](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF) and the [llama.cpp b10999 Windows CPU build](https://github.com/ggml-org/llama.cpp/releases/tag/b10999). Adjust the paths below to match your installation. The launcher uses the base model for every route unless the V3 file exists at the specified path.

```powershell
# Resolve the bundled sample relative to this checkout for the walkthrough.
$env:FORGE_WORKSPACE_ROOT = (Get-Location).Path
$launch = @{
    PythonPath      = $py
    LlamaServerPath = "$env:USERPROFILE\Tools\llama.cpp\b10999\llama-server.exe"
    ModelPath       = "$env:USERPROFILE\Models\Qwen2.5-Coder-7B-Instruct\qwen2.5-coder-7b-instruct-q4_k_m.gguf"
    LowMemory       = $true
    ContextSize     = 4096
}
$adapter = "$env:USERPROFILE\Models\forge-adapter-v3\forge-lora-v3-f16.gguf"
if (Test-Path -LiteralPath $adapter -PathType Leaf) {
    $launch.LoraPath = $adapter
}
& .\scripts\start-forge.ps1 @launch
```

Open [the Forge editor](http://127.0.0.1:5173/). The API listens on port `8000` and the model on port `8080`.

| Check | Address |
|---|---|
| Backend responds | [API health](http://127.0.0.1:8000/api/health) |
| Qwen server is reachable | [Model status](http://127.0.0.1:8000/api/model/status) |
| Test runner is ready | [Docker readiness](http://127.0.0.1:8000/api/sandbox/docker/readiness) |
| API reference | [Interactive API docs](http://127.0.0.1:8000/docs) |

The API health response is `{"status":"ok"}`. Check **Model status** separately for the loaded model. To build V3 from its training checkpoint, see [Adapter export](#from-a-notebook-checkpoint-to-a-local-adapter).

### 4. Enable test execution

With Docker Desktop running, build the Python and Node images. The initial build needs network access. Generated tests subsequently run with networking disabled.

```powershell
& .\scripts\build-sandbox-images.ps1
& $py scripts/verify_restored_workspace.py
```

The [verification script](scripts/verify_restored_workspace.py) exercises both images and the approval check in a temporary workspace. It can run independently of Qwen.

### Configuration

Use [`backend/.env.example`](backend/.env.example) as the template. Keep credentials in the ignored `backend/.env` or the process environment. Restart the API after changing settings.

| Setting | Effect |
|---|---|
| `FORGE_DATABASE_URL` | PostgreSQL connection for saved workspaces and retrieval. The template uses database `forg` on port `5432`. |
| `FORGE_WORKSPACE_ROOT` | Base directory for relative project paths. By default this is the Forge checkout. |
| `FORGE_DOCUMENTS_ROOT` | Directory available to the read-only document connector. |
| `FORGE_GITHUB_REPOSITORIES` and `FORGE_GITHUB_TOKEN` | Comma-separated repository allowlist and optional read credential for GitHub integration. |
| `FORGE_READ_DATABASES` | Named database connections with explicit table and column permissions. The template includes a SQLite example. |
| `FORGE_ADAPTER_AGENTS` | Comma-separated override of the specialists using V3. Leave unset for the [default routes](#specialist-agents). |
| `FORGE_DATASET_MANIFEST` and `FORGE_COST_CONFIG` | Identify the dataset and supply resource pricing for experiment reports. |

The quickstart sets `FORGE_WORKSPACE_ROOT` to the checkout for the current PowerShell session. Environment variables take precedence over `backend/.env`. For other repositories, choose their parent directory before starting the API.

The launcher sets `FORGE_MODEL_PATH`, `FORGE_MODEL_SERVER_PID` and `FORGE_LORA_PATH` from the running configuration. Use `-Threads` to change the CPU thread count (default 8). The launcher's default context is 8,192 tokens. The quickstart explicitly selects 4,096.

To shut down, preview the processes with `.\scripts\stop-forge.ps1 -WhatIf`. The [stop script](scripts/stop-forge.ps1) targets the process trees listening on ports `8080`, `8000` and `5173`. Once you have confirmed they belong to Forge, run `.\scripts\stop-forge.ps1`.

## Walk through a task

![Forge showing the sample TypeScript project, file explorer, editor and assistant](assets/readme/workspace.png)

### Check an answer against the repository

1. Click **Open folder**, choose [sample-frontend-app](sample-frontend-app) and open [TaskForm.tsx](sample-frontend-app/src/components/TaskForm.tsx) in Explorer. The screenshots use a copy named `task-board`.
2. Expand **Knowledge Base**, choose **Index** and wait for **Ready**. The panel displays the file, passage and vector counts for the saved revision.
3. Choose **Project** and ask the question below. **Current file** and **Files** narrow the scope. **Off** disables repository retrieval for the request.

> What is the initial priority in TaskForm? Give the value and the exact initialization line in one sentence.

![English chat showing Qwen's answer about the initial priority and its source links](assets/readme/answer.png)

The answer is **`medium`**. In the recorded session, the first source opened lines 8–32. [Line 10](sample-frontend-app/src/components/TaskForm.tsx#L10) contains the initial value. Asking “Which priorities are allowed?” leads to a different source, the [`Priority` union](sample-frontend-app/src/types.ts#L1) with `low`, `medium` and `high`.

![The editor opens the cited lines in TaskForm.tsx](assets/readme/source.png)

### Turn a behaviour into a regression test

Open [`buggyTaskLogic.ts`](sample-frontend-app/src/examples/buggyTaskLogic.ts) and select **Quality → Scan quality**. The recorded scan found zero issues across 12 files. Both helpers are syntactically valid. To check their behaviour, give them one completed task and one open task.

| Function | Expected result | Result in the sample | Why the assertion matters |
|---|---|---|---|
| `selectCompletedTasks` | Task `a` | Task `b` | Both lists have length one. Comparing IDs catches the reversed predicate. |
| `countOpenTasks` | `1` | `2` | Counting every item includes the completed task. |

Select **Unit** and **Generate tests**. Compare the proposed suite with this executable specification for a sibling file named `buggyTaskLogic.test.ts`.

```ts
import { expect, it } from 'vitest'
import type { Task } from '../types'
import { countOpenTasks, selectCompletedTasks } from './buggyTaskLogic'

const tasks: Task[] = [
  { id: 'a', title: 'Ship', priority: 'high', completed: true },
  { id: 'b', title: 'Plan', priority: 'low', completed: false },
]

it('selects completed tasks by identity', () => {
  expect(selectCompletedTasks(tasks).map(task => task.id)).toEqual(['a'])
})

it('counts only open tasks', () => {
  expect(countOpenTasks(tasks)).toBe(1)
})
```

Review the imports and expected values, choose **Run tests** and approve the Docker run. With these assertions, the sample produces two failures. In a working copy, change the first helper to filter on `task.completed` and the second to return `tasks.filter(task => !task.completed).length`. Save and rerun the same assertions. Both should pass. Keeping the inputs and expectations fixed isolates the effect of the repair.

![Quality scan with the task helpers visible in the editor](assets/readme/quality.png)

## Workspace guide

The [editor](frontend/src/EditorWorkspace.tsx) keeps the active file, assistant and bottom panel together. Open the bottom panel to switch between project output, static checks, Git, metrics and the terminal.

| Surface | Typical workflow |
|---|---|
| Explorer and editor | Reopen a saved project, browse folders and switch between file tabs. If a save conflicts with the disk version, keep a copy with **Download draft** before reloading. |
| Assistant | Start a conversation for a specific change. Attach a file or select a search scope. Open a source link to inspect the exact lines behind a reply. |
| Agents | Choose a specialist, describe the task and select **Run agent**. Use **Team review** for sequential analysis of the same file. |
| Output | Run **Inspect project** to see the workflow steps and inspect the project manifest. |
| Quality and Security | Open a finding at its source line. Review syntax, maintainability, duplication and sensitive file names alongside the scan summary. |
| Git & CI | Inspect status, diff or history. Run **AI review**, discover local checks and compare them with the workflow for the current commit. |
| Monitoring | Use **Refresh metrics**, **Refresh audit**, **Model status** or **Project report** to inspect an inference or tool run. |
| Terminal | Run commands in a trusted local project. The terminal uses a host shell with the current user's permissions. |
| Research Results | Explore the saved retrieval comparisons alongside the measured answer and citation scores. |

### Choosing a search scope

The [Knowledge Base](frontend/src/components/KnowledgeBase.tsx) controls retrieval for saved chat and **Run agent**. Search reads files from disk, so save edits before asking about a change.

| Scope | Search boundary | Example |
|---|---|---|
| **Off** | Skip indexed retrieval for this request | Explain the snippet pasted into chat. |
| **Current file** | One open file | Where is `priority` initialised? |
| **Files** | Up to 24 selected paths, including documents | Compare `TaskForm.tsx` with `types.ts`. |
| **Project** | All eligible files in the active project | Which components call this helper? |

Use **Index** after edits to refresh changed passages. **Rebuild** regenerates the project index from the saved files. **Clear** removes the project's search data and leaves the working tree intact. **Attach project docs** filters the file picker to Markdown, plain text and reStructuredText.

## Architecture

![Request flow from the editor through FastAPI to local inference, project storage and isolated test execution](assets/readme/architecture.png)

The React and TypeScript editor sends a task and project identity to FastAPI. The backend resolves accessible files, prepares evidence and checks the rendered prompt against the running model's context window. Qwen2.5-Coder-7B-Instruct runs in llama.cpp on loopback. PostgreSQL stores workspace state and indexed passages. A separate execution path handles generated code.

| User action | Backend behaviour | Where to inspect it |
|---|---|---|
| Ask a question | Stream text as server-sent events. Save the completed assistant reply in the selected conversation. | [Workspace chat](backend/app/workspace_api.py) |
| Choose a specialist | LangGraph uses an explicit agent or asks the model to choose from six. Invalid decisions stop the request. | [Workflow](backend/app/agent_workflow.py) |
| Attach evidence | Resolve local imports, gather eligible excerpts and optionally read up to three configured sources over MCP. | [Context selection](backend/app/context_selection.py) |
| Review a change | Inspect Git status, diff and history. Verify cited lines against the diff. | `/api/git/inspect` and [review cases](scripts/evaluate_review_local.py) |
| Run a generated test | Check approval and Docker readiness, execute a temporary suite and collect results. | `/api/tests/validate` |
| Prepare delivery | Discover checks, inspect quality and security findings, then draft a deployment plan. | `/api/ci/plan` and `/api/deploy/plan` |

### Repository layout

| Path | Responsibility |
|---|---|
| [`frontend/src/`](frontend/src/) | React 19 and TypeScript workbench, assistant, API clients and research views |
| [`backend/app/`](backend/app/) | FastAPI routes, LangGraph orchestration, model clients, retrieval, storage and execution |
| [`backend/tests/`](backend/tests/) | API, workflow, indexing, model routing and sandbox tests |
| [`sample-frontend-app/`](sample-frontend-app/) | React task board with component tests, typed task helpers and regression examples |
| [`datasets/`](datasets/) | Six source preparation pipelines, split manifests, QLoRA training and model benchmarks |
| [`evaluation/`](evaluation/) | Executable cases and comparison inputs |
| [`benchmarks/rag-study/`](benchmarks/rag-study/) | Frozen questions, ranking traces, Qwen outputs and resource measurements |
| [`scripts/`](scripts/) | Service lifecycle, sandbox builds, experiment runners and verification commands |
| [`.github/workflows/`](.github/workflows/) | Application CI and opt-in AI review |

### From a selected file to a project-aware answer

The sample's `TaskForm.tsx` declares the initial value of `priority`. Its [type definition](sample-frontend-app/src/types.ts) lists the legal values. Asking for the default and asking which priorities are allowed sound similar, yet the answers come from different declarations. The import collector follows the relationship between the component and its type file.

- **Python** supports common absolute and relative imports, aliases and package initialisers. Standalone backend requests use the Python abstract syntax tree.
- **JavaScript and TypeScript** support local imports, directory indexes and common project aliases. The editor reads literal and single-wildcard mappings from the applicable project configuration.
- **Selection order** gives direct dependencies priority over deeper ones. The collector bounds the search to 12 files and 100,000 characters overall. The server checks the rendered prompt with the model tokenizer.

### Conversation history and retries

The [saved conversation service](backend/app/workspace_api.py) derives a stable answer ID from the request ID. A browser retry can recover the completed result in the same conversation. For an action that created a file, this avoids writing a second copy. If the stored retrieval evidence has become stale, Forge asks for a new request.

A project-wide answer may contain text from several files. When the developer narrows the scope, earlier assistant messages carrying retrieval metadata are excluded from the short history. The service keeps up to four messages and 2,000 characters of eligible history. The past conversation remains visible without silently extending the new search scope.

The [action selector](backend/app/workspace_actions.py) distinguishes an example of a release note from a request to create one. It returns either `reply` or `file_changes`. The application validates the proposed path, content and operation. It can accept a JSON object wrapped in a Markdown fence or containing literal line breaks in a source string, a practical improvement identified during live editor checks.

### Long responses and token budgets

The [generation client](backend/app/inference.py) checks the server's finish reason. On a length stop it sends the exact partial assistant message back to llama.cpp for continuation. This preserves indentation and partial JSON strings. The server budget is checked again because the preceding output now occupies input space. Forge limits each logical answer to four rounds, 8,192 cumulative output tokens and 100,000 characters. A generation trace records the individual rounds.

## Specialist agents

![The Agents panel and manual specialist selection](assets/readme/agents.png)

Each [specialist](backend/app/agents.py) has its own instructions and output format. Select one explicitly or let the [LangGraph workflow](backend/app/agent_workflow.py) route the task. The router sees the task first. Forge then adds the selected code, diff, connector evidence and relevant source passages to the specialist's prompt.

| Specialist | Example request | Output | Model with V3 loaded |
|---|---|---|---|
| **Code Analysis** | “Check this helper for incorrect assumptions about empty input.” | Summary, evidence for a finding and a next step | Base |
| **Code Review** | “Compare this diff with the old completion filter.” | Verdict, findings on added lines and regression tests to add | Base |
| **Debugging** | “The test expects task `a` and gets `b`. Explain the mismatch.” | Root cause, minimal repair and verification steps | V3 |
| **Test Generation** | “Cover mixed, empty and all-completed task lists.” | A single test code block | V3 |
| **Documentation** | “Document the values accepted by `TaskForm` and when it calls `onAdd`.” | Markdown grounded in the supplied code | V3 |
| **DevOps** | “Use the package scripts to plan a test and production build.” | Plan, commands and verification steps | V3 |

### Model routing

The [adapter policy](backend/app/model_adapters.py) keeps one Qwen base in memory. With V3 loaded, specialist requests select scale `1` or `0`. Review uses the base model because it detected all six planted regressions in the local diff comparison. Analysis uses the base model on the strength of its PrimeVul score. The [benchmark table](#how-the-benchmarks-shaped-the-routing-policy) gives the corresponding model results.

**Run agent → Test Generation** returns a specialist's code block. **Generate tests** uses the base model through `POST /api/tests/generate`, which returns structured code and explanation fields for the test runner. Ordinary chat also uses the base model. These separate routes let the editor validate a runnable suite independently of the specialist's free-form response.

### Team review

The [team endpoint](backend/app/agents.py) accepts two or three distinct specialists and runs them in order. Earlier responses enter the next prompt as untrusted evidence. The result includes each response and cumulative prompt and completion token counts. In the two-item comparison, team requests took 1.7–5.2 times as long and used roughly three to four times as many prompt tokens for equivalent measured quality. A single specialist is the economical choice for a narrowly scoped task.

## Test execution and safety

![Approval, Docker isolation and review of a proposed repair](assets/readme/execution.png)

### Execution boundaries

| Action | Controls |
|---|---|
| Create a file in saved chat | Forge validates the operation, path and contents. A new file can be written automatically when the checks pass. Existing files and flagged changes require review. |
| Apply an edit | Review the [proposal diff](frontend/src/components/ProposalDiff.tsx). The [exact-match editor](backend/app/file_edits.py) checks that the target is unambiguous and records a backup. |
| Run a generated suite | The [test service](backend/app/generated_tests.py) requires approval, validates the path and runner, creates a temporary sibling test and removes it after the run. |
| Execute a shell command | The integrated terminal and host runner operate with local permissions. Use them only for trusted projects. |
| Use retrieved evidence | Source text, issue bodies, database rows and agent responses enter the prompt as untrusted data. Only the application can grant an approved operation. |

The [Docker runner](backend/app/docker_sandbox.py) uses `forge-sandbox-python:latest` for pytest and `forge-sandbox-node:latest` for Vitest. It runs as `65534:65534` with networking disabled, all capabilities dropped, privilege escalation blocked and the root filesystem and workspace mounted read-only. Default limits are one CPU, 1,024 MiB of memory and 128 processes. Generated tests have a maximum timeout of 120 seconds. The runner requires a ready Docker image and never switches a generated suite to the host.

The [isolation checks](scripts/verify_section6_isolation.py) cover network access, privileges, write protection, CPU, memory and process limits. The [end-to-end exercise](scripts/e2e_forge_path.py) follows a test through approval, repair and rerun in a checkout. It also checks the effect of Windows line endings on the workflow.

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

### Static analysis and repair verification

The [quality service](backend/app/quality.py) examines Python, JavaScript and TypeScript sources. [Python metrics](backend/app/quality_metrics.py) use parsed syntax trees and isolated Ruff checks. The [TypeScript checker](backend/app/typescript_quality.cjs) uses the compiler API. The [security audit](backend/app/security_audit.py) combines security findings with a filename scan for credentials and key files. It identifies sensitive files by name without reading their contents.

The quality study compared static tools and Qwen on twelve labelled examples. When both rule and line had to match, static tools reached 80% F1 and the model reached 25%. Scoring the same model outputs by category alone gave 87.5% F1. The difference explains why Forge validates source references before treating them as navigation targets.

Independent Docker checks distinguished all four original security cases from their reference repairs. Three of four model proposals passed the same checks. The fourth retained the original path behaviour, which the check caught before acceptance.

The [refactoring experiment](scripts/eval_refactoring.py) reduced 39 decision points to 19 across eight functions and mean maximum nesting from 2.75 to 1.62. All eight passed the hidden tests. An additional inspection of `merge_intervals` identified an in-place update, illustrating why mutation checks complement return-value assertions.

## Integrations and delivery

### Read-only connectors

The [MCP server](backend/app/mcp_server.py) exposes configured tools to the [client](backend/app/mcp_client.py). A specialist workflow can attach up to three connector calls. Inspect `GET /api/connectors` to see the available sources. The server owns paths and credentials.

| Source | Configuration | Use in a task |
|---|---|---|
| Documents | Set `FORGE_DOCUMENTS_ROOT` to a reference directory. | Compare an implementation with a local specification. |
| GitHub | Allow specific repositories and supply read access for private data. | Bring issue or repository context into a review. |
| Database | Configure named sources and permitted tables and columns in `FORGE_READ_DATABASES`. | Read selected fields without exposing arbitrary SQL to the model. |

[Connector evidence](backend/app/connector_context.py) is kept separate from the trusted task. Forge also [screens command suggestions](backend/app/command_safety.py) and [redacts sensitive text](backend/app/security.py). In 15 synthetic probes, V3 lost one refusal. Tool permissions and human approval are enforced independently of the model's response.

### GitHub Actions

The [CI workflow](.github/workflows/ci.yml) runs on pushes and pull requests with read-only repository permissions. The backend job compiles Python, runs pytest with coverage, exercises the security smoke checks and validates documentation links and the starter dataset. The frontend job runs Vitest with coverage and builds the TypeScript application. The workflow publishes `backend-coverage`, `security-smoke` and `frontend-dist`. [AI review](.github/workflows/ai-review.yml) uses a separately configured trusted runner.

For private CI reads in **Git & CI**, allow the repository in `FORGE_GITHUB_REPOSITORIES` and configure `FORGE_GITHUB_TOKEN` or authenticate locally with `gh auth login`.

### Checking the revision and planning deployment

The CI binding exercise looked up a real workflow run. With the expected repository, commit, workflow path and run ID, the panel displayed success and three artifacts. Changing the requested commit withheld the conclusion and artifacts. A repository outside the allowlist stopped the lookup before a network request. The frontend also discards results for a selection that has since changed.

The deployment exercise used three project shapes. A Node web application produced test, build and Docker suggestions. A Python service produced container and Compose options. A library containing only packaging metadata yielded no deployment target. The plans document why a command applies and leave actual publication to the operator.

## API reference

The local API base URL is `http://127.0.0.1:8000/api`. The running service exposes [interactive documentation](http://127.0.0.1:8000/docs) and the [OpenAPI schema](http://127.0.0.1:8000/openapi.json). The examples below use PowerShell 7 from the repository root.

### Inspect the sample without inference

```powershell
$api = 'http://127.0.0.1:8000/api'
Invoke-RestMethod "$api/health"
(Invoke-RestMethod "$api/agents") | Select-Object id, label

$sample = @{ workspace_path = 'sample-frontend-app' } | ConvertTo-Json
$scan = Invoke-RestMethod -Method Post -Uri "$api/quality/scan" `
    -ContentType 'application/json' -Body $sample
$scan | Select-Object status, files_scanned, summary, duration_ms, mutating
```

The scan resolves the sample relative to the workspace root set in the quickstart. Each finding includes a path, severity, category and suggested action. The `mutating` field is `false` for this operation.

### Retrieve source lines directly

After indexing the sample in the editor, select its saved project ID and submit a scoped search. This request returns passages and per-engine status without generating an answer.

```powershell
$projects = Invoke-RestMethod "$api/workspace/projects"
$folder = (Resolve-Path -LiteralPath './sample-frontend-app').Path
$project = $projects | Where-Object { $_.path -eq $folder } | Select-Object -First 1
if (-not $project) { throw 'Open sample-frontend-app in Forge first.' }

$knowledge = "$api/workspace/projects/$($project.id)/knowledge"
Invoke-RestMethod $knowledge
$query = @{
    scope = 'current'
    opened = 'src/components/TaskForm.tsx'
    question = 'What is the initial priority in TaskForm?'
} | ConvertTo-Json
$hits = Invoke-RestMethod -Method Post -Uri "$knowledge/search" `
    -ContentType 'application/json' -Body $query
$hits.engines
$hits.results | Select-Object path, start_line, end_line, score
```

### Run a specialist with the selected evidence

Reuse the project above. The workflow retrieves the requested files, adds the relevant passages to the prompt and sends the result to the documentation specialist.

```powershell
$request = @{
    agent_id = 'documentation'
    task = 'Document the priority values and the initial selection in TaskForm.'
    rag = @{
        project_id = $project.id
        scope = 'files'
        paths = @('src/components/TaskForm.tsx', 'src/types.ts')
    }
} | ConvertTo-Json -Depth 5
$reply = Invoke-RestMethod -Method Post -Uri "$api/workflows/agent" `
    -ContentType 'application/json' -Body $request
$reply.selected_agent
$reply.steps
$reply.result | Select-Object model, status, result, usage
```

The response separates the selected specialist, completed steps, retrieval metadata and generated text. Use the `X-Forge-Request-ID` response header to correlate a request with its log entries.

### Endpoint directory

All paths below are relative to `/api`. The [application routes](backend/app/main.py), [workspace routes](backend/app/workspace_api.py) and [knowledge routes](backend/app/rag_api.py) define the request and response models.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/model/status`, `/sandbox/docker/readiness` | Inspect inference and execution services independently. |
| `POST` | `/workspace/conversations/{conversation_id}/chat/stream` | Stream a reply in a saved conversation using server-sent events. |
| `POST` | `/workspace/projects/{project_id}/knowledge/index` | Start an asynchronous refresh. Poll the parent `knowledge` endpoint for progress. |
| `POST` | `/workspace/projects/{project_id}/knowledge/reference` | Check a cited path, digest and line range against saved content. |
| `POST` | `/agents/run`, `/agents/team`, `/workflows/agent` | Invoke one specialist, run a team or route a task with additional evidence. |
| `POST` | `/tests/generate`, `/tests/validate`, `/tests/analyze-failure` | Generate a candidate, execute an approved suite and interpret failure output. |
| `POST` | `/quality/scan`, `/security/audit`, `/git/review` | Inspect code quality, sensitive filenames and changes. |
| `POST` | `/ci/plan`, `/ci/current`, `/deploy/plan` | Discover checks, bind remote CI to the revision and plan deployment. |
| `GET` | `/metrics/summary`, `/metrics/trajectories`, `/audit/summary` | Inspect timings, request traces and audit events. |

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

We froze the 4-bit NF4 base and trained rank-16 adapters with alpha 32 on seven projections. This updated 40.4 million parameters, about 0.53% of the model. One epoch used assistant-only loss, an effective batch of 16 and a cosine learning-rate schedule starting at 0.0002. The V3 training mix applies a 1,024-token limit and a cap of 6,000 examples per specialist.

| Run | Hardware | Examples | Time | Validation loss |
|---|---|---:|---:|---:|
| [V2, Transformers and PEFT](datasets/train-qlora.ipynb) | 2 × T4 | 23,498 | 5.95 h | 1.462 → 1.409 |
| [V3, Unsloth](datasets/train-qlora-unsloth.ipynb) | 1 × T4 | 21,132 | 5.95 h | 1.520 → 1.461 |

The training sets differ. Loss alone cannot isolate the effect of the training stack. We used the V3 checkpoint selected by validation loss and exported an 80.7 MB GGUF adapter for local use.

### From a notebook checkpoint to a local adapter

Use the [V3 notebook](datasets/train-qlora-unsloth.ipynb) to save the trained PEFT adapter. Convert it to F16 GGUF with `convert_lora_to_gguf.py` from llama.cpp `b10999` and the matching Qwen2.5-Coder-7B-Instruct base configuration and tokenizer. The resulting GGUF is the `LoraPath` input to the [launcher](scripts/start-forge.ps1). Keep the Q4_K_M base at `ModelPath`.

The exported adapter has **392 tensors**. Each of 28 layers contributes two low-rank matrices for each of seven projections. The [artifact inspector](backend/app/model_artifact.py) distinguishes a complete model, a GGUF adapter and a training checkpoint.

At startup, Forge sets the global adapter scale to zero. Each inference request then carries an explicit selection. This keeps review and specialist test generation on their intended routes even when llama.cpp retains the previously loaded adapter.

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

### From ranked passages to a citation

1. **Refresh the index.** The [indexer](backend/app/rag_index.py) compares saved content with the project snapshot and reuses unchanged passages. The [encoder](backend/app/rag_embeddings.py) runs locally using ONNX Runtime.
2. **Rank candidates.** The [hybrid search service](backend/app/rag_hybrid.py) requests up to 20 candidates per engine for a normal workspace query. Each search runs inside a database savepoint so an error in one engine leaves the others available. The response distinguishes `ok`, `empty` and `failed`.
3. **Merge and validate.** Each engine votes once per passage. Overlapping line ranges from the same file become one span. The [workspace service](backend/app/rag_service.py) selects up to ten spans and checks their project, paths and content hashes against the files on disk.
4. **Fit the prompt.** The [context selector](backend/app/context_selection.py) prepares excerpts within the available budget. The [token budget](backend/app/token_budget.py) accounts for the model's chat template and space for the answer.
5. **Open the source.** Each citation identifies a path, line range and content digest. The [reference endpoint](backend/app/rag_api.py) checks that the saved file still matches before the editor can navigate to the cited lines.

### Retrieval and answer metrics

Gold evidence identifies a file and a line range. A matching passage must overlap that range in the same file. An answer may rely on more than one evidence range, so the study distinguishes finding one supporting passage from recovering every labelled passage.

| Measure | Interpretation |
|---|---|
| Recall@5 and Recall@10 | The share of the question's gold evidence found in the first five or ten candidates. |
| Precision@5 | How many of the five rank positions contain evidence hits under the scorer's matching rule. |
| MRR@10 | How early the first evidence hit appears. A match at rank 1 scores 1, rank 2 scores 0.5, and a question with no match in the first ten scores 0. |
| Packed recall | The share of gold evidence still present after packing up to three complete passages into 320 excerpt tokens. |
| Answer and citation scores | The value or identifier in the model response and the validity of the cited passage are checked separately. A correct answer with a link to the wrong lines gets no grounded-answer credit. |

The study links the [labelled questions](benchmarks/rag-study/questions.json), [raw rankings](benchmarks/rag-study/rankings.jsonl), [saved Qwen responses](benchmarks/rag-study/qa.jsonl) and [scoring implementation](scripts/score_rag.py).

### Identifier matching and graph traversal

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

**Answer quality.** The [answer panel](benchmarks/rag-study/qa.jsonl) contains 35 Qwen responses, five per condition, with the adapter disabled. BM25, the pair and all three engines each answered five questions correctly. Of four answers needing a citation, the first two methods supplied four valid references each and the three-engine method supplied two. All seven methods abstained on the one unanswerable question.

**Assertion quality.** The [Docker experiment](benchmarks/rag-study/tests.jsonl) crossed retrieval on and off with V3 on and off for two inputs. Docker caught the same omission in all eight generated assertions. Each expected list left out the case-folded whole identifier. This is why the test workflow checks expectations against executable behaviour as well as syntax.

### Results by question type

![Two-engine and three-engine recall at five by question family](assets/readme/families.png)

For the 32 name questions, adding graph evidence brought Recall@5 from 90.6% to 100%. For 31 meaning questions the pair reached 41.9% and all three reached 38.7%. For 19 relationship questions the corresponding figures were 62.3% and 59.6%. The mix of question types explains how the best overall ranking can differ from the best result for a specific task.

One question asked which handler the parent passes to a child. The model correctly named `toggleTask`, then cited its definition. The labelled evidence was the binding in `App.tsx`. Keeping separate scores for the value, citation and combined answer makes this distinction visible in the [saved responses](benchmarks/rag-study/qa.jsonl).

![Research Results showing the seven conditions and answer-level comparison](assets/readme/research.png)

## Runtime

### CPU quantisation and batching

The November CPU comparison used a 16 GiB laptop. Both quantised exports passed all eight executable exercises. Q4_K_M delivered about 70% more tokens per second while saving 3.42 GB of model storage.

| Export | Model file | Native decode speed | Exercise results |
|---|---:|---:|---:|
| Q4_K_M | 4.68 GB | 5.57 tokens/s | 8/8 |
| Q8_0 | 8.10 GB | 3.27 tokens/s | 8/8 |

The [December batching experiment](scripts/measure_cpu_batches.py) used a separate Qwen artifact. With four parallel sequences, aggregate decoding rose from 3.95 to 7.78 tokens/s. The batch completed in 15.28 seconds, compared with 4.81 seconds for one sequence. This favours batching for offline jobs and a single slot for interactive use.

![Monitoring tab with request history and local execution measurements](assets/readme/monitor.png)

**Monitoring** records routing, tools, generation rounds, time to first token, visible output latency and resource use. Energy and cost estimates depend on measured power and configured rates. Forge distinguishes an explicit zero rate from an unspecified price.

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

### Application checks

Run from the repository root with the virtual environment created in [Run locally](#run-locally). These commands cover application tests, the production build, security checks, dataset validation and documentation.

```powershell
& $py -m pytest backend/tests -q
& $py scripts/security-smoke.py
& $py scripts/verify_starter_dataset.py
npm --prefix frontend test
npm --prefix frontend run build
& $py scripts/check-doc-links.py
```

### Offline retrieval scores

The [scorer](scripts/score_rag.py) uses the Python standard library and the saved results. It regenerates [`ragStudy.json`](frontend/src/ragStudy.json), which powers **Research Results**. This path runs independently of Qwen, PostgreSQL and Docker. An unchanged score produces an empty diff.

```powershell
& $py -m pytest backend/tests/test_rag_study.py -q
& $py scripts/score_rag.py
git diff -- frontend/src/ragStudy.json
```

### Reproduce the retrieval study

The published [study artifacts](benchmarks/rag-study/) support offline scoring directly. A full remeasurement uses the original corpus at `e7228cd43519881e0c131ace3ea1f5242a7349c1`, including both sample documents. Set `FORGE_RAG_SNAPSHOT_REPO` to a private clone containing that revision.

<details>
<summary>Full measurement protocol and commands</summary>

Use a separate checkout for new measurements. Follow the installation steps for Python, the frontend, PostgreSQL, pgvector, the encoder and the Python sandbox. The index runner creates temporary projects inside rolled-back transactions after normal schema initialisation.

Use the 4,096-token launcher configuration with V3 loaded and `LowMemory` enabled. The [generation runner](scripts/rag_generation.py) checks the model, adapter and context size. It uses temperature zero, seed 42, 24 output tokens for answers and 48 for assertions. Request hashes bind each row to its prompt, adapter scale, generation settings, output cap and source revision.

The following commands replace measured artifacts in the selected checkout. Omit `--fresh` only to resume a stage with unchanged settings.

```powershell
git -C $env:FORGE_RAG_SNAPSHOT_REPO cat-file -e 'e7228cd43519881e0c131ace3ea1f5242a7349c1^{commit}'
if ($LASTEXITCODE -ne 0) { throw 'Select the original study checkout.' }
& $py scripts/evaluate_rag.py
& $py scripts/rag_memory.py
& $py scripts/rag_generation.py base --fresh
& $py scripts/rag_generation.py tests --fresh
& $py scripts/rag_generation.py qa --fresh
& $py scripts/score_rag.py
```

</details>

## Troubleshooting

| Symptom | First check |
|---|---|
| Editor opens but generation fails | Inspect `/api/model/status` and verify the model path. Use `.\scripts\check-model-export.ps1 -Path $launch.ModelPath` to inspect the export. |
| Index remains partial | Run the infrastructure check against the same database as the API. Restart after enabling pgvector, then index again. |
| A cited line has moved | Save the file and refresh the index. Clearing a project index removes its stored retrieval data and leaves source files in place. |
| Run tests is unavailable | Inspect `/api/sandbox/docker/readiness` and build the image for the selected language. |
| CI status is unknown | Check the repository allowlist, read access, remote commit and workflow run for that commit. |

## Engineering report and experiments

The 62-page engineering report follows the research questions from prior work and system design through source processing, experiments and conclusions. The linked records below let readers inspect the notebooks, test cases and scoring code behind the results. [Read the report](rap/Forge.pdf)

| Topic | Evidence and entry point |
|---|---|
| Training | [QLoRA notebook](datasets/train-qlora.ipynb) · [V3 Unsloth notebook](datasets/train-qlora-unsloth.ipynb) |
| Model evaluation | [Final benchmark notebook](datasets/final-benchmark.ipynb) |
| Repository retrieval | [Saved runs](benchmarks/rag-study/) · [Regeneration](#reproduce-the-retrieval-study) · [Ranking runner](scripts/evaluate_rag.py) · [Scorer](scripts/score_rag.py) |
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
