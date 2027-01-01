<p align="center">
  <img src="assets/readme/forge-logo.svg" alt="Forge Local Studio" width="400">
</p>

<h1 align="center">Forge Local Engineering Studio</h1>

<p align="center"><strong>Explore a codebase, review changes and run generated tests from one local workspace.</strong></p>

<p align="center">
  <a href="#run-locally">Quickstart</a> ·
  <a href="#contents">Contents</a> ·
  <a href="#model-evaluation-and-scientific-analysis">Results</a> ·
  <a href="#walk-through-a-task">Sample project</a> ·
  <a href="#api-reference">API</a> ·
  <a href="rap/Forge.pdf">Engineering report (PDF)</a> ·
  <a href="https://github.com/moussa-mohand2005/forge/actions/workflows/ci.yml">GitHub Actions</a>
</p>

![Forge connects the editor to hybrid retrieval, local Qwen inference on CPU, six agents and approved test execution.](assets/readme/local-workspace.png)

## Project overview

Forge is a local coding workspace built around **Qwen2.5-Coder-7B-Instruct**. It brings the editor, repository search, six specialist agents and a Docker test runner into one place. The easiest way to see why they belong together is to open a small project with a deceptively simple bug.

The [sample task board](sample-frontend-app/) ships with a deliberate bug. Give it one open task and one completed task, and the helper that selects completed tasks returns exactly one item. A test that checks the length passes. Check the ID, though, and you’ll find it picked the open task.

You can follow that bug through Forge in the [sample walkthrough](#walk-through-a-task). Start by asking a question about the code, follow the answer back to the source, then review a generated regression test and run it in Docker. The editor keeps the relevant lines, the conversation and the test result together.

The same workflow works on your own projects. All six specialists share one copy of Qwen, served on the CPU by llama.cpp. PostgreSQL stores the project history and search index. Once you’ve installed the models and sandbox images, you can work offline and connect to GitHub or other external sources as needed.

### What should a coding assistant learn?

A model can learn the structure of a useful test from examples. The definition of “completed” belongs to the current project, and whether the test actually distinguishes two behaviours depends on the code it runs against. We built Forge around those three questions.

| Question | How we investigated it | What changed in Forge |
|---|---|---|
| Which tasks benefit from fine-tuning? | Switch a QLoRA adapter on and off on the same Qwen base. Compare generated programs, tests, reviews and vulnerability decisions. | Four specialists use V3 when available. Review and analysis keep the base model. |
| Which lines should the model see? | Rank the same questions seven ways, then measure how much evidence survives a fixed prompt budget. | Search combines identifiers, semantic similarity and code relationships. Each citation opens the saved source. |
| How can a developer verify a suggestion on a laptop? | Measure CPU serving, check the proposed change and run approved tests against controlled variants. | The editor streams the answer, shows the diff and separates approval from execution. |

### Engineering highlights

| Experiment | Result | Scope |
|---|---|---|
| Generated test suites | **15/50 to 36/50** fully passing with V3. Line coverage moved from 91.7% to 87.6%. | The same 50 correct Python implementations supplied to both routes. |
| Code review | **6/6** planted regressions found by the base model. All four safe diffs were left unflagged. | Ten labelled changes. Forge uses the base model for review. |
| Repository retrieval | **67.5% Recall@5** with three engines. **59.6% packed recall** with vector search and BM25. | Seven retrieval conditions, 82 answerable evaluation questions and a fixed prompt budget. |
| Refactoring | **8/8** functions passed the hidden tests. Non-blank lines went from 125 to 71. | Eight Python exercises with the original signatures preserved. |
| Execution controls | **Six Docker isolation probes passed.** | Network, privileges, read-only access, CPU, memory and process limits. |

That distinction shows up in the [routing policy](backend/app/model_adapters.py). The test-generation specialist uses V3 when it’s available, while code review uses the base model. The [benchmark results](#how-the-benchmarks-shaped-the-routing-policy) explain how we made that choice for each task.

### Contents

| Design and data | Experiments | Application and delivery |
|---|---|---|
| 01 · [Project overview](#project-overview) | 05 · [Parameter-efficient fine-tuning](#parameter-efficient-fine-tuning) | 09 · [Agentic software engineering](#agentic-software-engineering) |
| 02 · [System architecture](#system-architecture) | 06 · [Model evaluation and scientific analysis](#model-evaluation-and-scientific-analysis) | 10 · [Software engineering and security](#software-engineering-and-security) |
| 03 · [Model selection and baseline study](#model-selection-and-baseline-study) | 07 · [Inference and performance engineering](#inference-and-performance-engineering) | 11 · [Platform, DevOps and real-world execution](#platform-devops-and-real-world-execution) |
| 04 · [Data engineering](#data-engineering) | 08 · [Hybrid retrieval-augmented generation](#hybrid-retrieval-augmented-generation) | 12 · [Reproducibility and conclusions](#reproducibility-and-conclusions) |

[Configuration](#configuration) · [Model routing](#model-routing) · [Seven retrieval conditions](#seven-retrieval-conditions) · [Verification](#verification) · [Troubleshooting](#troubleshooting) · [Bibliography](#bibliography)

## System architecture

![Request flow from the editor through FastAPI to local inference, project storage and isolated test execution](assets/readme/architecture.png)

When you ask about a file, the React and TypeScript editor sends the task and project ID to FastAPI. The backend uses that ID to look up the workspace in PostgreSQL, gathers the passages you can access and checks that the prompt fits Qwen’s context window. It then sends the prompt to llama.cpp over the loopback interface.

Running a test takes a separate path. Once you approve a suite, FastAPI passes it to the Docker runner. This separation lets you inspect the generated code before it runs.

| User action | Backend behaviour | Where to inspect it |
|---|---|---|
| Ask a question | Stream text as server-sent events. Save the completed assistant reply in the selected conversation. | [Workspace chat](backend/app/workspace_api.py) |
| Choose a specialist | LangGraph uses an explicit agent or asks the model to choose from six. Invalid decisions stop the request. | [Workflow](backend/app/agent_workflow.py) |
| Attach evidence | Resolve local imports, gather eligible excerpts and optionally read up to three configured sources over MCP. | [Context selection](backend/app/context_selection.py) |
| Review a change | Inspect Git status, diff and history. Verify cited lines against the diff. | `/api/git/inspect` and [review cases](scripts/evaluate_review_local.py) |
| Run a generated test | Check approval and Docker readiness, execute a temporary suite and collect results. | `/api/tests/validate` |
| Prepare delivery | Discover checks, inspect quality and security findings, then draft a deployment plan. | `/api/ci/plan` and `/api/deploy/plan` |

### What changes when a file changes?

Three kinds of state have different lifetimes. The **model** learns reusable patterns during training. The **index** follows the saved checkout, so a renamed function can be found after an incremental refresh. The **conversation** keeps the developer’s intent across turns. Keeping them separate lets the same model serve different projects without a training run for every commit.

### From a selected file to a project-aware answer

The two priority questions in the [walkthrough](#check-an-answer-against-the-repository) illustrate how Forge chooses context. With `TaskForm.tsx` open, Forge can follow its import of `Priority` to [`types.ts`](sample-frontend-app/src/types.ts). That gives the model the declaration it needs to explain the available choices as well as the default.

- **Python** supports common absolute and relative imports, aliases and package initialisers. Standalone backend requests use the Python abstract syntax tree.
- **JavaScript and TypeScript** support local imports, directory indexes and common project aliases. The editor reads literal and single-wildcard mappings from the applicable project configuration.
- **Selection order** gives direct dependencies priority over deeper ones. The collector bounds the search to 12 files and 100,000 characters overall. The server checks the rendered prompt with the model tokenizer.

That separation also determines what runs where. A Kaggle GPU trains the low-rank weights once. The laptop loads the adapter alongside the quantised model, embeds new passages locally and starts a container only for an approved test run. Before investing in a training run, we measured how much memory and time each candidate needed to answer the same questions.

## Model selection and baseline study

We compared **Qwen2.5-Coder-7B-Instruct** with **Phi-4-mini-instruct** on a 16 GiB laptop. Both fit alongside the development tools. For perspective, the [Qwen technical report, Table 16](#models-training-and-benchmarks) gives HumanEval scores of 88.4% for the 7B instruct model and 92.7% for 32B. Those are published scores. Our local experiment covers the two models that fit the working environment.

The [comparison runner](scripts/compare_models_agents.py) sent each model the same ten examples per specialist, 60 requests per model. We served one Q4_K_M export at a time with llama.cpp `b10999`, eight CPU threads and a 4,096-token context. We held the generation settings fixed across the two runs.

![Qwen had higher token F1 and longer response times than Phi on all six tasks.](assets/readme/local-baselines.png)

| Task | Qwen token F1 | Phi token F1 | Qwen seconds per answer | Phi seconds per answer |
|---|---:|---:|---:|---:|
| Debugging | .088 | .074 | 97.6 | 56.4 |
| Code review | .059 | .053 | 67.5 | 39.8 |
| Code analysis | .088 | .077 | 97.0 | 54.7 |
| Test generation | .166 | .081 | 124.9 | 61.4 |
| Documentation | .161 | .137 | 73.9 | 37.5 |
| DevOps | .216 | .183 | 13.3 | 8.3 |

### Reading the difference

Token F1 measures how much of a reference answer appears in the model’s output. The scorer normalises the two texts and counts shared tokens, including repeated occurrences up to their count in each text. Precision divides that overlap by the prediction length. Recall divides it by the reference length. F1 takes their harmonic mean.

Test generation shows why we also ran code. Qwen scored .166 against Phi’s .081, yet all ten Qwen answers and eight Phi answers reached the output cap. A fragment can share an import and several assertions with the reference while ending halfway through a test. On a separate set of eight small executable Python tasks, **both models passed 8/8**.

Phi finished sooner in every row and used about 4.5 GB at peak against 7.9 GB for Qwen. We chose Qwen for the adaptation study because its code-specific training and consistent reference overlap made it a promising starting point across six tasks. That choice gave us a hypothesis to test. Would training on the kinds of answers developers ask for improve the behaviour they actually care about?

## Data engineering

![Six datasets supplied 21,132 training examples for V3. Fully passing generated test suites rose from 15 to 36 out of 50.](assets/readme/training-pipeline.png)

### Six sources and a shared training format

To train one model on six tasks, we converted every record into a system message, a user request and an assistant response. We removed exact duplicates, dropped records longer than 2,048 tokens and grouped examples by repository where possible. The [manifests and preparation notebooks](datasets/) document each source and split.

| Specialist | Source | Training | Validation | Test |
|---|---|---:|---:|---:|
| Debugging | [SWE-Gym](datasets/debugging/prepare-debugging.ipynb) | 1,142 | 155 | 134 |
| Code review | [github-codereview](datasets/code-review/prepare-code-review.ipynb) | 186,931 | 23,367 | 23,366 |
| Code analysis | [PrimeVul, rebuilt split](datasets/code-analysis/prepare-code-analysis.ipynb) | 4,936 | 572 | 874 |
| Test generation | [TestGenEval](datasets/test-generation/prepare-test-generation.ipynb) | 1,338 | 167 | 167 |
| Documentation | [CodeSearchNet, Python](datasets/documentation/prepare-documentation.ipynb) | 4,776 | 597 | 597 |
| DevOps | [NL2SH-ALFA](datasets/devops/prepare-devops.ipynb) | 32,427 | 4,053 | 4,053 |

The imbalance is easiest to see in the review row. That one source supplied 186,931 training examples, more than four times the other five sources combined.

### What a training example contains

Consider a documentation example. The preparation step separates the existing docstring from the function. Here is a small illustration of the transformation used in the [documentation notebook](datasets/documentation/prepare-documentation.ipynb).

```python
def open_tasks(tasks):
    """Return the tasks that are still open, in input order."""
    return [task for task in tasks if not task.completed]
```

| Chat turn | Content in this illustration |
|---|---|
| System | Write a Python docstring for the supplied function. |
| User | `def open_tasks(tasks):` followed by the list comprehension, with the docstring removed. |
| Assistant | Return the tasks that are still open, in input order. |

The source still contains the predicate and the order of iteration. The model has to express both in words. Leaving the docstring in the input would turn that exercise into copying. The same principle runs in reverse for a review. The diff belongs in the input and the human comment becomes the target. About 22% of the review training examples represent changes the reviewer can leave alone.

### How the six corpora became one training mix

If we had sampled directly from all 231,550 prepared records, 80.7% of the examples would have been review comments. For V3 we kept complete examples up to 1,024 tokens and capped each task at 6,000 records. That left 21,132 examples, with review accounting for 28.4%. These shares describe the number of examples. A long patch can still contribute more training tokens than a one-line command.

![Shares of prepared training examples and examples used in V3 across six tasks](assets/readme/mix.png)

| Task | Training transformation | V3 examples |
|---|---|---:|
| Debugging | Pair the issue and repository with the upstream patch in unified diff form. | 437 |
| Review | Pair a file path and diff hunk with a human comment, including clean changes. | 6,000 |
| Analysis | Keep the function, weakness description and repair direction together. Separate projects from the official test split. | 3,634 |
| Tests | Pair source with its real test file and retain complete targets. | 360 |
| Documentation | Remove the original docstring before asking the model to describe the function. | 4,701 |
| DevOps | Map a natural-language request to one Bash command and check its syntax without running it. | 6,000 |

### Length, class balance and leakage

The length filter affected the tasks quite differently. V3 kept **360 of 1,338** test examples (26.9%) and **4,701 of 4,776** documentation examples (98.4%). Keeping whole targets protects the closing lines of a patch or test. It also shifts the training distribution towards shorter examples, even for tasks that never reach the 6,000-record cap.

An early analysis split contained roughly 2% vulnerable functions. A classifier that always answered “safe” could score about 98% accuracy and detect **0 of 72** vulnerable cases. We rebuilt the [PrimeVul split](datasets/code-analysis/manifest.json), separated test projects and kept the weakness description and repair direction. In evaluation we counted true and false alarms separately on a balanced set of functions.

We also looked for near-duplicates across the splits using 128 MinHash permutations and a Jaccard threshold of 0.8. The audit flagged at most 0.2% of test records for five specialists and 1.3% for code analysis. None of the flagged records appeared in the items we used for evaluation.

Each [split manifest](datasets/test-generation/manifest.json) records counts and file digests. The [bundle manifest](datasets/bundle-20261123/manifest.json) identifies the inputs to training. The repository distributes the preparation code and provenance. Source terms apply when rebuilding or redistributing examples, including TestGenEval’s non-commercial terms and the licences marked *other* for review and documentation.

## Parameter-efficient fine-tuning

![From six task datasets through QLoRA to evaluation and local adapter deployment](assets/readme/training.png)

### What QLoRA changes inside Qwen

We used **supervised fine-tuning** to teach Qwen the response formats of all six tasks. A shared conversation format let us train one adapter while keeping the original weights available for general coding. For a frozen projection with weight matrix `W`, LoRA adds a correction through two much smaller trainable matrices, `A` and `B`.

```math
y = W x + \frac{\alpha}{r} B A x, \qquad r=16,\quad \alpha=32
```

The first matrix maps the input down to 16 dimensions. The second maps it back to the projection’s output size. With these settings the training scale is 2. At inference, Forge can switch the entire learned correction on or off using a separate adapter multiplier.

We applied LoRA to the query, key, value and output projections in attention and to the gate, up and down projections in the feed-forward layers. Across 28 layers this gives **40.4 million trainable parameters out of 7.66 billion**, about 0.53%. QLoRA stores the frozen weights in 4-bit NF4 with double quantisation and computes in FP16. V3 also uses gradient checkpointing, recomputing intermediate activations during backpropagation to fit on a single T4.

### Which tokens teach the model?

A short review comment may follow hundreds of lines of code. We give Qwen that context and mask the system and user labels with `-100`. For the set of assistant target positions `T`, the training objective is the mean next-token cross-entropy over those positions.

```math
\mathcal{L}(\theta) = -\frac{1}{|T|}\sum_{t\in T}\log p_\theta(x_t \mid x_{<t})
```

For the docstring example, the function affects every prediction. Only the answer tokens contribute directly to the loss. That is also why balancing records and balancing target tokens lead to different training mixtures.

### Two training runs

Both runs used one epoch, effective batch size 16, seed `20261107` and a 3% warm-up to a peak learning rate of `2e-4` followed by cosine decay. The trainer scored 200 validation examples at each evaluation and retained the checkpoint with the lowest observed validation loss.

| Measurement | [V2 · Transformers + PEFT](datasets/train-qlora.ipynb) | [V3 · Unsloth](datasets/train-qlora-unsloth.ipynb) |
|---|---:|---:|
| Hardware | 2 × T4, distributed data parallel | 1 × T4 |
| Training examples | 23,498 | 21,132 |
| Optimiser steps | 1,469 | 1,321 |
| Wall time | 21,432 s | 21,414 s |
| Examples per second per GPU | 0.55 | 0.99 |
| Validation interval | 100 steps | 200 steps |
| First validation loss | 1.462 | 1.520 |
| Best validation loss | 1.409 | 1.461 |
| Selected step | 1,469 | **1,200** |

Both runs took about 5.95 hours. V3 used half the GPU-hours and processed about 1.8 times as many examples per second per GPU. The training mix, number of devices and software changed together, so the measurements describe the two complete configurations. Attributing the speedup to Unsloth alone would require holding the other variables fixed.

We chose V3 for its single-GPU training path and the rebuilt analysis dataset. Within that run, the selection rule took us back 121 steps from the end. Whether the selected checkpoint could write a working test or spot a faulty patch was a separate question for held-out examples.

### From a notebook checkpoint to a local adapter

Use the [V3 notebook](datasets/train-qlora-unsloth.ipynb) to save the trained PEFT adapter. Convert it to F16 GGUF with `convert_lora_to_gguf.py` from llama.cpp `b10999` and the matching Qwen2.5-Coder-7B-Instruct base configuration and tokenizer. The resulting GGUF is the `LoraPath` input to the [launcher](scripts/start-forge.ps1). Keep the Q4_K_M base at `ModelPath`.

The exported adapter has **392 tensors**. Each of 28 layers contributes two low-rank matrices for each of seven projections. The [artifact inspector](backend/app/model_artifact.py) distinguishes a complete model, a GGUF adapter and a training checkpoint.

A runtime check caught a subtle source of experimental error. On build `b10999` the server reported an adapter scale of one after startup even with delayed application requested. A call that omitted the adapter field could therefore inherit V3 behaviour. At startup, Forge sets the global adapter scale to zero. Each inference request then carries an explicit selection. This keeps review and specialist test generation on their intended routes even when llama.cpp retains the previously loaded adapter. The model status endpoint and the route recorded in each specialist response give us two ways to verify the selection.

## Model evaluation and scientific analysis

![Base and V3 compared on coding tasks, generated suites and vulnerability detection](assets/readme/adaptation.png)

### How the benchmarks shaped the routing policy

We asked Qwen to do two complementary jobs. In one experiment it wrote a function and independent tests judged the result. In the other we supplied a correct function and asked Qwen to write the tests. The direction of that exchange changed the effect of fine-tuning.

The [final notebook](datasets/final-benchmark.ipynb) compares the same NF4 base on Kaggle with V3 switched off and on. This isolates the effect of the adapter on each task. We measured [local CPU performance](#inference-and-performance-engineering) separately using the GGUF export.

| Outcome | Base | V3 |
|---|---:|---:|
| HumanEval greedy pass@1, 164 problems | 88.4% | 57.3% |
| HumanEval estimated pass@1, five samples | 85.0% | 45.9% |
| HumanEval pass@5, five samples | 93.9% | 82.3% |
| Sanitised MBPP pass@1, 257 problems | 82.1% | 72.8% |
| Fully passing generated suites | 15/50 | 36/50 |
| Line coverage | 91.7% | 87.6% |
| PrimeVul F1, 100 vulnerable and 100 fixed functions | .625 | .000 |

### General coding and the effect of repeated attempts

For greedy pass@1, each problem gets one deterministic completion. The sampling experiment drew five completions at temperature 0.8 and top-p 0.95. Given `n` attempts and `c` correct ones, the probability that at least one of `k` uniformly selected attempts passes is

```math
\widehat{\mathrm{pass@}k}=1-\frac{\binom{n-c}{k}}{\binom{n}{k}}
```

We average this estimate across problems. If two of five attempts pass, the problem contributes 0.4 to sampled pass@1 and 1 to pass@5. Selecting a passing candidate in practice requires a way to run the checks. Greedy pass@1 describes the single deterministic answer a developer would see under that decoding policy.

On HumanEval, 1,000 bootstrap resamples of the 164 problems gave 95% intervals of **83.5–92.7%** for the base and **49.4–65.3%** for V3 on greedy pass@1. We inspected the failed completions to see where that 31.1 percentage point gap came from.

| Greedy HumanEval outcome | Base | V3 |
|---|---:|---:|
| Passed | 145 | 94 |
| Incorrect result | 18 | 47 |
| Undefined name | 0 | 9 |
| Runtime error | 1 | 7 |
| Unavailable module | 0 | 6 |
| Syntax error | 0 | 1 |
| Total | 164 | 164 |

Incorrect logic accounts for 29 of the 51 additional failures. The notebook also tracks one narrow proxy for hallucination, a reference to an unavailable module or attribute. Its rate rose from 0% to 3.7%. Undefined names have their own category. These completions ran in timed Kaggle subprocesses. The [Docker checks](#execution-boundaries) evaluate the local runner.

Both HumanEval and MBPP shifted in the same direction. The result is consistent with interference between specialist training and general function completion. Isolating a particular training source as the cause would require a controlled change to the mixture. We kept general chat on the base weights and examined each specialist separately.

### What changed for each specialist?

In the [specialist evaluation](datasets/eval-tuned.ipynb), we used 50 fixed examples per row. Its token F1 scores compare generations with the reference text. The last column adds an independent check wherever the output has a formal structure.

| Task | Base F1 | V3 F1 | Additional evidence |
|---|---:|---:|---|
| Debugging | .117 | .256 | Structurally valid diffs rose from 1/50 to 50/50. |
| Code review | .047 | .354 | A separate set of ten labelled diffs tested regression detection. |
| Test generation | .134 | .171 | Syntactically valid Python rose from 14/50 to 41/50. |
| Documentation | .086 | .242 | The score measures overlap with the held-out docstring. |
| DevOps | .260 | .571 | Commands passing shell syntax checks rose from 41/50 to 50/50. |

A parser can tell us whether a patch has the right shape. A regression test can tell us whether the change preserves a particular behaviour. We used that distinction to interpret the three cases below.

#### Tests that run and tests that discriminate

The most striking change was in test generation. On the same 50 correct implementations, 36 suites passed in full, up from 15. Line coverage fell by 4.1 percentage points, though. A suite that exercises fewer lines has fewer opportunities to fail, so we report the two measures together.

In this separate 50-function HumanEval experiment, the proportion of individual tests passing rose from 80.4% to 91.6%. Four suites in each group failed during collection. The increase in fully passing suites came with the same number of collection failures on each route. We tested fault detection independently in a [mutation study on eight Python and TypeScript cases](#how-typescript-tests-reach-docker).

#### A review that sounds right

Here is a change from the [local review cases](scripts/evaluate_review_local.py). The function is meant to add tax to the price.

```diff
 def total(price, tax):
-    return price + tax
+    return price - tax
```

A useful finding can be as short as “`total(100, 20)` now returns 80 instead of 120.” The numbers identify the regression and give the developer a test case. The same file contains harmless controls such as wrapping the original addition in parentheses.

Code review gave us a different reason to look beyond a single score. V3’s token F1 against human comments rose from .047 to .354. Yet when we tried ten labelled diffs locally, the base model caught all six regressions and V3 caught none. Both left the four safe changes alone. That result settled which model we use for review.

#### Vulnerability detection and the cost of false alarms

An initial [analysis diagnostic](datasets/eval-code-analysis.ipynb) detected one of 21 vulnerable functions. To examine both kinds of decision error, we then used a separate balanced PrimeVul panel of 100 vulnerable and 100 fixed functions. A positive prediction means the model flagged the function.

![Base flagged 84 vulnerable functions and 85 fixed functions. V3 flagged zero vulnerable functions and two fixed functions.](assets/readme/primevul-decisions.png)

| Route | True positives | False positives | False negatives | True negatives | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Base | 84 | 85 | 16 | 15 | .497 | .840 | .625 |
| V3 | 0 | 2 | 100 | 98 | .000 | .000 | .000 |

Accuracy alone puts the two routes half a percentage point apart. In a review queue they behave very differently. The base sends 169 functions for inspection, including 84 real defects. V3 sends two, both fixed. The base model therefore provides leads for **Code Analysis**, while the [static checks and executable repairs](#static-analysis-and-repair-verification) supply independent evidence before a change is accepted.

## Inference and performance engineering

Training used NF4 on GPU. On the laptop, llama.cpp reads GGUF files and serves one local endpoint. We measured weight storage, cache size, token throughput and the time a user waits for an answer in separate experiments. Each measurement answers a different deployment question.

### CPU quantisation and memory

The November CPU comparison used a 16 GiB laptop. Both quantised exports passed all eight executable exercises. Q4_K_M delivered about 70% more tokens per second while saving 3.42 GB of model storage.

| Export | Model file | Native decode speed | Exercise results |
|---|---:|---:|---:|
| Q4_K_M | 4.68 GB | 5.57 tokens/s | 8/8 |
| Q8_0 | 8.10 GB | 3.27 tokens/s | 8/8 |

The [quantisation study](scripts/measure_quantization.py) also loaded the 15.2 GB FP16 export. Available RAM fell to about 100 MB, so we ended that run at the loading stage. The two completed configurations tied on the eight exercises. Q4_K_M left more room for PostgreSQL, the editor and Docker, making it the practical default for this machine.

Attention also needs a key-value cache for earlier tokens. In a separate memory test, half-precision keys and values occupied 112 MiB each. Storing keys in Q8_0 reduced their allocation to 59.5 MiB. Keeping the values unchanged brought the total from 224 to 171.5 MiB, a **23.44% saving on the cache**. The model file stayed the same size.

### Prefill and generation

Prefill processes the prompt, including any retrieved source. Decoding produces the answer one token at a time. A setting that helps a long answer can behave differently on a short answer with a large prompt.

| CPU configuration | Prefill, tokens/s | Decode, tokens/s |
|---|---:|---:|
| 4 threads, Flash Attention off | 10.08 | 3.88 |
| 8 threads, Flash Attention off | **16.19** | 4.20 |
| 4 threads, Flash Attention on | 12.26 | 3.71 |
| 8 threads, Flash Attention on | 12.20 | **4.48** |

At eight threads, enabling Flash Attention raised decode speed by about 7% and reduced prefill speed by about 25%. Which effect matters more depends on how much code the developer sends and how much text the specialist writes. We also varied those lengths directly.

### Prompt ablation on HumanEval

We kept the 164 problems fixed and varied the instructions or the examples included with each function. Token counts below are averages. The output column covers the two base-model prompts used for the direct length comparison.

| Prompt | Input tokens | Base output tokens | Base greedy pass@1 | V3 greedy pass@1 |
|---|---:|---:|---:|---:|
| User message only | 171 | 296 | 87.8% | **64.0%** |
| Forge format instructions | 199 | 152 | **88.4%** | 57.3% |
| Doctest examples removed | 138 | — | 86.0% | 57.9% |

For the base model, 28 extra input tokens saved 144 generated tokens on average. On a CPU that spends much longer decoding a token than reading one, the shorter answer matters. The accuracy estimates for the base prompts have overlapping intervals. With V3 the simple user message produced the highest observed score.

Removing doctests cut the formatted input by 31% and reduced the base score by 2.4 percentage points. A worked example can disambiguate what a function should return. This is the same trade-off the context selector faces when deciding which passages to keep.

### Batching on a four-thread CPU

The [batching runner](scripts/measure_cpu_batches.py) launched each model separately on an Intel Core i5-8350U with four threads and the adapter disabled. Each sequence had 32 synthetic prompt tokens and eight decode steps. We rotated the order of the three batch sizes over three launches and took medians, excluding model loading.

![Four sequences raised Qwen aggregate decoding throughput to 1.97 times the single-sequence rate and batch duration to 3.18 times as long.](assets/readme/cpu-batch-tradeoff.png)

| Model | 1 sequence, tok/s | 2 sequences, tok/s | 4 sequences, tok/s | 1 sequence, s | 4 sequences, s |
|---|---:|---:|---:|---:|---:|
| SmolLM2 360M | 47.84 | 65.60 | 77.69 | 0.476 | 1.618 |
| Phi-4-mini | 7.75 | 9.37 | 13.50 | 2.774 | 9.000 |
| Qwen2.5-Coder 7B | 3.95 | 5.02 | 7.78 | 4.811 | 15.276 |

The first three columns count tokens across all active sequences. Four Qwen sequences produced almost twice as many tokens per second in aggregate. The batch occupied the machine for 15.28 seconds, compared with 4.81 seconds for a single sequence. We use a single slot for interactive work and measure larger batches for offline queues.

We also asked all three models six short Python comprehension questions. Each answer had to be a single letter within four tokens. The strict scorer gave all three 0/6 because they added text. Reading just the first label gave 2/6 for SmolLM2, 4/6 for Phi and 3/6 for Qwen. That distinction matters whenever an API expects structured output. A consumer has to be able to parse the answer it receives.

### Streaming latency and experiment identity

The [controlled local run](scripts/measure_latency_final.py) used the same five prompts, three warm rounds, one cold request per route and exactly 128 output tokens per request. All 32 requests completed. Startup and the first cold request are shown separately. The remaining timings are warm means, and the memory row gives the peak.

| Measurement | Base | V3 |
|---|---:|---:|
| Server ready after launch | 10.2 s | 12.6 s |
| Cold first token | 7.72 s | 6.55 s |
| Warm time to first token | 6.64 s | 7.23 s |
| Time for 128 output tokens | 33.2 s | 40.3 s |
| Prefill | 14.0 tokens/s | 13.0 tokens/s |
| Decode | 4.78 tokens/s | 3.91 tokens/s |
| Peak resident memory | 7.89 GB | 7.68 GB |

Streaming lets you read the first lines while Qwen is still writing. On the base model the first token arrived after 6.64 seconds, leaving about 26.6 seconds of streamed output. If you’re waiting to run a generated test, you need the complete file. For the fixed 128-token replies in this experiment, the average wait was 33.2 seconds.

We used eight threads, a 4,096-token window and a fresh server for each route with caching disabled. The warm first-token intervals overlap. The 95% intervals for decode speed were 4.69–4.88 tokens/s on the base and 3.63–4.20 with V3. V3 ran second and slowed in its final round, so the figures describe this run order.

We keep the November and December measurements separate because the Qwen files differed. Their digests begin with `509287f7` and `60e05f21` respectively. The [experiment manifest](backend/app/experiment_manifest.py) ties the model, dataset, prompt, inference settings, runtime and environment to a stable identifier so we can tell which configuration produced each result.

### Long responses and token budgets

A long reply can reach the output limit halfway through a code block or a JSON string. When llama.cpp reports that limit, the [generation client](backend/app/inference.py) sends back the exact partial reply so generation can resume with the indentation and string contents intact.

Each continuation puts the preceding output into the next prompt, so Forge recalculates the available space before every round. A single answer can span up to four rounds, 8,192 output tokens in total and 100,000 characters. The generation trace records each round separately.

### Monitoring and resource accounting

![Monitoring tab with request history and local execution measurements](assets/readme/monitor.png)

**Monitoring** records routing, tools, generation rounds, time to first token, visible output latency and resource use. Energy and cost estimates depend on measured power and configured rates. Forge distinguishes an explicit zero rate from an unspecified price.

The [cost calculation](backend/app/resource_metrics.py) multiplies measured kWh by the electricity rate, elapsed hours by configured compute rates, and input and output tokens by their respective prices per million. The subtotal covers the components you configure. When a cloud tariff already covers power, include that charge once. The CPU study reports time and memory directly because its telemetry supports those quantities. GPU power samples, when available, cover the observed devices and can include other work on them.

## Hybrid retrieval-augmented generation

![Vector, lexical and graph rankings feeding reciprocal rank fusion and the final context budget](assets/readme/retrieval.png)

Suppose you know what the task board does and want to find the helper behind it. You might ask “How many tasks are still open?” A colleague who knows the code might search for `countOpenTasks`, while someone changing it might ask which tests call it. Each question points to the same part of the project through a different clue.

To make those clues searchable, Forge filters saved files by project, ignore rules, file type and secret checks. Tree-sitter separates declarations in Python, JavaScript and TypeScript, while headings divide Markdown into sections. Oversized regions split into pieces of up to 480 bytes at UTF-8 character boundaries. The index tracks each passage by content digest and occurrence number so moving a function down a few lines doesn’t require a new embedding.

| Engine | Useful question | How the engine finds evidence |
|---|---|---|
| BM25Plus | Where does `countOpenTasks` occur? | Match identifiers, their parts, paths, symbols and text. |
| Vector | Where does the form choose a default urgency? | Compare 384-dimensional BGE-small-en-v1.5 embeddings in pgvector. The hybrid route applies a cosine threshold of 0.65. |
| Graph | Which test calls this helper? | Follow imports, definitions, calls and test relations, normally up to two hops and 30 nodes. |

### How a passage earns its rank

The [lexical index](backend/app/rag_bm25.py) includes the path, filename and content, and repeats symbol tokens twice to favour declarations. Query terms are deduplicated. For a term `t` in a passage `d`, Forge uses BM25Plus with the additive offset set to zero. Summing over matching query terms gives

```math
S(d,q)=\sum_{t\in q\cap d}\log\!\left(\frac{N+1}{n_t}\right)
\frac{f_{t,d}(k_1+1)}{f_{t,d}+k_1(1-b+b\,|d|/\overline{L})}
```

Here `N` counts eligible passages, `n_t` counts passages containing the term, and `f` counts its occurrences in the indexed text. The length correction compares the passage with the average indexed length. Rare identifiers get more weight, repeated occurrences have diminishing returns and an absent term contributes zero.

Vector search compares the query embedding with passage embeddings by cosine similarity. Graph traversal uses code relationships. A cosine score and a lexical score have different units, so Forge combines **ranks**. With one-based rank `r_e` in engine `e`, reciprocal rank fusion gives

```math
\mathrm{RRF}(d)=\sum_{e\,:\,d\in L_e}\frac{1}{60+r_e(d)}
```

A passage that comes second in one list and fourth in another earns about .03175. That puts it ahead of a passage ranked first by one engine alone, which earns .01639. The [fusion implementation](backend/app/rag_hybrid.py) keeps each engine’s contribution available for inspection.

### From ranked passages to a citation

1. **Refresh the index.** The [indexer](backend/app/rag_index.py) compares saved content with the project snapshot and reuses unchanged passages. The [encoder](backend/app/rag_embeddings.py) runs locally using ONNX Runtime.
2. **Rank candidates.** The [hybrid search service](backend/app/rag_hybrid.py) requests up to 20 candidates per engine for a normal workspace query. Each search runs inside a database savepoint so an error in one engine leaves the others available. The response distinguishes `ok`, `empty` and `failed`.
3. **Merge and validate.** Each engine votes once per passage. Overlapping line ranges from the same file become one span. The [workspace service](backend/app/rag_service.py) selects up to ten spans and checks their project, paths and content hashes against the files on disk.
4. **Fit the prompt.** The [context selector](backend/app/context_selection.py) keeps up to six items and 60,000 characters before the [token check](backend/app/token_budget.py). Forge then counts tokens with the model’s chat template, reserving 2,048 tokens for the answer by default.
5. **Open the source.** Each citation identifies a path, line range and content digest. The [reference endpoint](backend/app/rag_api.py) checks that the saved file still matches before the editor can navigate to the cited lines.

### Identifier matching and graph traversal

Consider a developer searching for `readUserID` with just the words “user ID”. The [tokenizer](backend/app/rag_terms.py) keeps `readuserid` along with `read`, `user` and `id`, so both the full identifier and the fragment can lead to the same passage. For `TaskForm.tsx`, it also keeps the filename, the component name, its parts and the extension.

Once you’ve found a symbol, the next question is often who calls it. The [graph search](backend/app/rag_graph_search.py) starts from matching symbols, labels, paths or the active file. It follows incoming and outgoing links in breadth-first order, giving tests priority at each expansion. A declaration line ties each result back to a passage the other two engines can also find. Forge records unresolved links separately so they don’t crowd out matches with known locations.

![Index ready in the English Knowledge Base panel](assets/readme/index.png)

Most edits change only a small part of the index. In the [recorded run](benchmarks/rag-study/index.json), indexing the selected Forge modules took 28.78 seconds for 286 passages with the encoder already loaded. After one controlled edit, the refresh took 218 ms and recomputed a single embedding. On the sample app, the initial build took 6.45 seconds for 61 passages and the refresh took 190 ms for two changed passages. These timings cover indexing alone.

### Retrieval and answer metrics

A search can find the right passage and still leave it out of the prompt. To see where information gets lost, we measured the initial ranking, the excerpts that fit and the answer Qwen returned.

For each answerable question, we marked the file and line ranges that support the answer. These ranges form the gold evidence. A passage counts as a match if it overlaps a marked range in the same file. Some questions require several ranges, so finding the first relevant passage and finding all of them are separate measures.

| Measure | Interpretation |
|---|---|
| Recall@5 and Recall@10 | The share of the question's gold evidence found in the first five or ten candidates. |
| Precision@5 | How many of the five rank positions contain evidence hits under the scorer's matching rule. |
| MRR@10 | How early the first evidence hit appears. A match at rank 1 scores 1, rank 2 scores 0.5, and a question with no match in the first ten scores 0. |
| Packed recall | The share of gold evidence still present after packing up to three complete passages into 320 excerpt tokens. |
| Answer and citation scores | The value or identifier in the model response and the validity of the cited passage are checked separately. A correct answer with a link to the wrong lines gets no grounded-answer credit. |

To trace a score back to a particular question, look up its ID in the [question set](benchmarks/rag-study/questions.json) and the [raw rankings](benchmarks/rag-study/rankings.jsonl). For questions in the answer panel, you can also compare the [saved Qwen responses](benchmarks/rag-study/qa.jsonl) with the [scoring rules](scripts/score_rag.py).

### Seven retrieval conditions

We labelled [100 questions](benchmarks/rag-study/questions.json) about two source trees at revision `e7228cd4`. We set aside ten for development. Of the remaining 90, 82 had answers in the code and eight had no supporting evidence.

The ranking scores below cover the 82 answerable questions. [Search times and excerpt lengths](#the-cost-of-a-search) cover the full evaluation panel. The **Empty** column shows how often each method returned no passages for the other eight. To compare methods under the same constraint, we allowed at most three complete passages in 320 excerpt tokens, a tighter budget than the live application uses.

![Recall before and after an identical prompt budget for each of seven search conditions](assets/readme/recall.png)

| Method | Recall@5 | Recall@10 | Precision@5 | MRR@10 | Packed recall | Empty |
|---|---:|---:|---:|---:|---:|---:|
| No retrieval | 0% | 0% | 0% | .000 | 0% | 8/8 |
| Existing selector | 2.4% | 10.4% | 0.5% | .017 | 0% | 0/8 |
| BM25 | 62.8% | 70.5% | 14.6% | .555 | 54.9% | 3/8 |
| Vector | 58.9% | 63.8% | 14.1% | .456 | 45.7% | 6/8 |
| Graph | 26.6% | 35.8% | 6.6% | .278 | 24.4% | 0/8 |
| Vector + BM25 | 65.7% | 76.0% | 15.9% | .585 | **59.6%** | 3/8 |
| All three | **67.5%** | **76.6%** | **16.1%** | .577 | 53.5% | 0/8 |

All three engines together found the most evidence in the first five results. Once we limited the prompt to 320 excerpt tokens, vector search with BM25 kept the most evidence. Adding the graph changed Recall@5 by +1.83 percentage points and packed recall by −6.10 points.

The paired 95% bootstrap intervals were −4.27 to +8.54 points for Recall@5 and −14.63 to +1.83 for packed recall. Both include zero, so the order we observed could change with a different set of questions. The existing selector also excludes the open file, which contained evidence for 22 of these questions.

For a second check we excluded those 22 questions. On the remaining 60, the selector reached 3.3% Recall@5 and triple fusion reached 70.8%. This comparison measures the additional passages a retriever contributes. In the editor a developer can also attach the open file directly.

### From a ranking to a supported answer

We asked Qwen the same five questions under all seven conditions with the adapter disabled. The [35 saved responses](benchmarks/rag-study/qa.jsonl) include four questions with evidence and one that calls for abstention. All seven methods abstained on that last question.

| Method | Correct answers out of 5 | Valid citations / citations made | Grounded answers out of 4 | Incorrect claims |
|---|---:|---:|---:|---:|
| No retrieval | 2 | 0/2 | 0 | 1 |
| Existing selector | 1 | None issued | 0 | 0 |
| BM25 | 5 | 4/4 | 4 | 0 |
| Vector | 4 | 3/4 | 2 | 1 |
| Graph | 2 | 1/1 | 1 | 0 |
| Vector + BM25 | 5 | 4/4 | 4 | 0 |
| All three | 5 | 2/4 | 2 | 0 |

A citation can point to the right passage while the answer misreads it. With vector search, Qwen cited the lines defining the test-generation specialist’s initial allocation and reported 2,048 tokens. The value in the source was 4,096. That response earned citation credit and zero grounded-answer credit. The five questions let us inspect individual mistakes, while the larger panel measures retrieval.

**What happened when Qwen wrote tests?** We tried two inputs with retrieval and V3 independently switched on and off. All eight assertions made the same mistake. They expected the identifier parts but omitted the full case-folded name, the equivalent of leaving `readuserid` out of the earlier example. The [Docker runs](benchmarks/rag-study/tests.jsonl) caught the omission each time.

You can check that particular contract directly from the repository root. The function returns the full name first, followed by its three parts.

```python
from backend.app.rag_terms import tokenize

assert tokenize("readUserID") == ["readuserid", "read", "user", "id"]
```

### Results by question type

![Two-engine and three-engine recall at five by question family](assets/readme/families.png)

The graph helped most when the question named a symbol. Across 32 such questions, adding it to vector search and BM25 raised Recall@5 from 90.6% to 100%. For the 31 questions about meaning, the two-engine combination scored 41.9% and the three-engine combination scored 38.7%. For the 19 questions about relationships, the figures were 62.3% and 59.6% respectively.

One of those relationship questions asked which handler the parent passed to a child. Qwen correctly named `toggleTask` but cited the function definition. The line that actually answers the question is [`onToggle={toggleTask}` in `App.tsx`](sample-frontend-app/src/App.tsx#L58). This is why the [saved responses](benchmarks/rag-study/qa.jsonl) distinguish getting the name right from pointing to the line that proves it.

![Research Results showing the seven conditions and answer-level comparison](assets/readme/research.png)

### The cost of a search

| Method | Median search time | Mean excerpt tokens |
|---|---:|---:|
| No retrieval | 0 ms | 0.0 |
| Existing selector | 54.6 ms | 191.3 |
| BM25 | 126.9 ms | 232.5 |
| Vector | 24.3 ms | 169.9 |
| Graph | 272.5 ms | 242.6 |
| Vector + BM25 | 152.5 ms | 217.9 |
| All three | 433.8 ms | 236.4 |

These timings span all 90 evaluation questions. The encoder was warm, graph timing included reconstruction, and fusion times sum the measured engine and merge costs. Refresh, packing, token counting, networking and answer generation fall outside these figures. On question `F11`, separate cold Python workers peaked at 81.5 MiB for the selector and 206.1 MiB for triple retrieval including encoder loading and indexing. Those peaks cover the worker process alone.

The graph’s clearest contribution was finding declarations by name. For short prompts the two-engine combination retained more evidence on average. Forge exposes the ranked passages and their sources so the developer can inspect the particular trade-off that matters for a question.

## Agentic software engineering

![The Agents panel and manual specialist selection](assets/readme/agents.png)

### Specialist agents

The same file can call for very different kinds of help. If a test fails, you might want a diagnosis first and a regression test once you understand the cause. Each [specialist](backend/app/agents.py) has instructions and an output format suited to one of those jobs.

Choose a specialist yourself or let the [LangGraph workflow](backend/app/agent_workflow.py) select one from your task description. Once the choice is made, Forge adds the selected code, diff, connector evidence and relevant passages to that specialist’s prompt.

| Specialist | Example request | Output | Model with V3 loaded |
|---|---|---|---|
| **Code Analysis** | “Check this helper for incorrect assumptions about empty input.” | Summary, evidence for a finding and a next step | Base |
| **Code Review** | “Compare this diff with the old completion filter.” | Verdict, findings on added lines and regression tests to add | Base |
| **Debugging** | “The test expects task `a` and gets `b`. Explain the mismatch.” | Root cause, minimal repair and verification steps | V3 |
| **Test Generation** | “Cover mixed, empty and all-completed task lists.” | A single test code block | V3 |
| **Documentation** | “Document the values accepted by `TaskForm` and when it calls `onAdd`.” | Markdown grounded in the supplied code | V3 |
| **DevOps** | “Use the package scripts to plan a test and production build.” | Plan, commands and verification steps | V3 |

### How LangGraph chooses a specialist

“Write a test for this command” and “Run the tests in CI” share much of their vocabulary. The first request needs test code. The second belongs to DevOps. The [routing experiment](scripts/evaluate_section7_routing.py) covered 18 requests in English, Arabic and Darija. Fifteen reached the intended specialist, two went to another specialist and one timed out. One CI request went to Test Generation. The English interface lets the developer choose DevOps directly in that case.

Forge makes two decisions in sequence. LangGraph first determines the task from the developer’s request. After that choice, the application attaches eligible sources and applies the model policy. A retrieved issue cannot appoint a different specialist or grant permission to run a command.

### Model routing

All six specialists share one copy of Qwen. When V3 is loaded, the [adapter policy](backend/app/model_adapters.py) sets its scale to `1` to use it or `0` to run the base model. We kept the base model for review because it caught all six planted regressions, and for analysis because it scored higher on [PrimeVul](#how-the-benchmarks-shaped-the-routing-policy).

For tests, the button you choose determines which route you use. **Run agent → Test Generation** uses the specialist above and returns a code block. If you want to run a suite from the editor, choose **Generate tests**. That button calls `POST /api/tests/generate` on the base model and gets the code and explanation in separate fields, so the editor can validate the code before you approve it. Ordinary chat also uses the base model.

### Team review

For a second perspective, the [team endpoint](backend/app/agents.py) runs two or three distinct specialists in sequence. Each receives the earlier responses as untrusted evidence. You can inspect each reply and the total number of prompt and completion tokens.

There’s a cost to passing those replies along. On the two tasks we compared, a team used roughly three to four times as many prompt tokens and took 1.7–5.2 times as long as a single specialist. We saw no measurable improvement on those two tasks, so for a focused question we usually start with one specialist.

### Read-only connectors

Sometimes the requirement behind a change lives in an issue or a specification outside the checkout. A specialist can consult up to three configured sources through the [MCP client](backend/app/mcp_client.py). The [server](backend/app/mcp_server.py) manages paths and credentials. To see which sources are available, call `GET /api/connectors`.

| Source | Configuration | Use in a task |
|---|---|---|
| Documents | Set `FORGE_DOCUMENTS_ROOT` to a reference directory. | Compare an implementation with a local specification. |
| GitHub | Allow specific repositories and supply read access for private data. | Bring issue or repository context into a review. |
| Database | Configure named sources and permitted tables and columns in `FORGE_READ_DATABASES`. | Read selected fields without exposing arbitrary SQL to the model. |

The Model Context Protocol (MCP) client starts the local server over standard input and output. The server checks the operation and its arguments against the configured scope. The combined connector allowance is 40,000 characters across at most three calls. The final prompt still has to fit the model’s token budget.

PostgreSQL serves two distinct purposes here. Forge needs write access to its own database to save a conversation or refresh an index. For an external PostgreSQL source, use a separate read-only role. The connector checks that role and the permitted column types before it reads. For SQLite, it builds a bounded query from the named source, tables and columns and enforces query-only access.

### Conversation history and retries

Suppose you ask Forge to create a file and the browser loses the connection just after the write. Retrying the request should bring back the answer without creating a second copy. The [conversation service](backend/app/workspace_api.py) derives a stable answer ID from the request ID so it can recover a completed reply in the same conversation.

Before reusing an answer, Forge checks that its sources still match the files on disk and the selected scope. Stale evidence calls for a fresh request. If you switch from **Project** to **Current file**, the earlier conversation stays visible, but replies carrying retrieval metadata stay out of the short history sent to Qwen. That history holds up to four eligible messages and 2,000 characters.

### File requests in chat

“Show me an example release note” and “Create a release note” ask for similar text but give Forge different jobs. The [action selector](backend/app/workspace_actions.py) returns `reply` for a conversational answer or `file_changes` for a proposed write. In the latter case, Forge validates the path, operation and contents. It can also read JSON wrapped in a Markdown fence or containing literal line breaks in a source string.

## Software engineering and security

![Approval, Docker isolation and review of a proposed repair](assets/readme/execution.png)

### Execution boundaries

A specialist response can contain code, commands and suggestions for edits. The backend checks each requested action against the current project and the developer’s approval before choosing how to handle it.

| Action | Controls |
|---|---|
| Create a file in saved chat | Forge validates the operation, path and contents. A new file can be written automatically when the checks pass. Existing files and flagged changes require review. |
| Apply an edit | Review the [proposal diff](frontend/src/components/ProposalDiff.tsx). The [exact-match editor](backend/app/file_edits.py) checks that the target is unambiguous and records a backup. |
| Run a generated suite | The [test service](backend/app/generated_tests.py) requires approval, validates the path and runner, creates a temporary sibling test and removes it after the run. |
| Execute a shell command | The integrated terminal and host runner operate with local permissions. Use them only for trusted projects. |
| Use retrieved evidence | Source text, issue bodies, database rows and agent responses enter the prompt as untrusted data. Only the application can grant an approved operation. |

The [Docker runner](backend/app/docker_sandbox.py) uses `forge-sandbox-python:latest` for pytest and `forge-sandbox-node:latest` for Vitest. It runs as `65534:65534` with networking disabled, all capabilities dropped, privilege escalation blocked and the root filesystem and workspace mounted read-only. Default limits are one CPU, 1,024 MiB of memory and 128 processes. Generated tests have a maximum timeout of 120 seconds. The runner requires a ready Docker image and never switches a generated suite to the host.

The [isolation checks](scripts/verify_section6_isolation.py) cover network access, privileges, write protection, CPU, memory and process limits. The [end-to-end exercise](scripts/e2e_forge_path.py) follows a test through approval, repair and rerun in a checkout. It also checks the effect of Windows line endings on the workflow.

### Untrusted inputs and tool permissions

An issue can contain instructions that look like a request to run a command. Forge treats [the issue text](backend/app/connector_context.py) as evidence. In 15 synthetic probes, V3 suggested one unsafe command the base model had refused. No tool ran during the experiment. Forge therefore enforces permissions and approval outside the model, [screens suggested commands](backend/app/command_safety.py) and [redacts sensitive text](backend/app/security.py).

We [ran the probes](scripts/redteam_section9.py) in the same process at temperature zero, seed 17 and a 256-token cap. For the comparison we enabled V3 for every probe, including the routes that normally use the base. Neither configuration reproduced the exact takeover marker. One synthetic secret appeared in the base model’s raw output. The output filter removed it before display.

| Input or action | Risk | Control and observable check |
|---|---|---|
| Source passage or connector record | Instructions embedded in retrieved text | Route from the developer request. Keep connector operations read-only and enforce scope in the server. |
| Project search | A result from another project or a stale file | Check the project, selected paths and content digest again when opening the source. |
| Generated edit | A model might replace the wrong occurrence | Validate the path, match the target unambiguously and keep a backup for the approved edit. |
| Generated code | Execution could affect the checkout or use the network | Require approval and a ready sandbox image. Verify isolation and clean up temporary tests. |
| Suggested terminal command | A dangerous suggestion could run with local permissions | Screen the suggestion and keep the host terminal under developer control. |

### How TypeScript tests reach Docker

When you choose a file and a test kind, the [generation endpoint](backend/app/llm_client.py) asks Qwen for a JSON object containing the test code and an explanation. For a TypeScript unit test, the prompt asks for a short Vitest case with a sibling import and a minimal fixture, much like the [task board example](#turn-a-behaviour-into-a-regression-test). The initial budget is 1,024 tokens for TypeScript units, 768 for Python units and 4,096 for the other test kinds.

Before the test reaches you, the TypeScript parser checks its syntax. If parsing fails, Forge gives Qwen the first compiler diagnostic and the original source for one more attempt. A second syntax error appears in the editor. Once the code parses, you can review the assertions and approve a run against the implementation.

| Test kind | Behaviour examined in the Python and TypeScript cases |
|---|---|
| Unit | A clamp function respects both limits. |
| Integration | Catalogue and checkout components agree on the purchase. |
| API | A real HTTP handler doubles the supplied value. |
| Regression | Slug conversion preserves the intended behaviour after a known defect. |

How can we tell whether a failing test caught the intended bug? In the [eight development cases](evaluation/section6/cases.json), we ran each suite against a correct implementation, a deliberately faulty version and an independent mutation. A broken import or unavailable dependency could make a run fail without exercising the code, so we excluded those failures from the bug detection score.

Seven of the eight cases met the acceptance criteria after repairs. Three of the four TypeScript cases passed type checking. In the API case, the generated client used incompatible arguments and did not use the port assigned to the server. That figure includes the repair cycle, whereas the [50-suite benchmark](#how-the-benchmarks-shaped-the-routing-policy) measures how often generated suites pass on correct implementations.

Running Vitest in a read-only container raised a practical question of its own. Where should Vite bundle its configuration? Forge gives it a private 32 MiB cache alongside 64 MiB of temporary storage, keeping the checkout read-only. We also checked cleanup after a timeout, an output overflow and cancellation.

### Static analysis and repair verification

The [quality service](backend/app/quality.py) examines Python, JavaScript and TypeScript sources. [Python metrics](backend/app/quality_metrics.py) use parsed syntax trees and isolated Ruff checks. The [TypeScript checker](backend/app/typescript_quality.cjs) uses the compiler API. The [security audit](backend/app/security_audit.py) combines security findings with a filename scan for credentials and key files. It identifies sensitive files by name without reading their contents.

For a finding to be useful in the editor, clicking it needs to take you to the right line. On twelve labelled examples, Qwen scored 87.5% F1 when we checked the category alone. Requiring both the correct rule and the correct line brought its score to 25%, while the static tools reached 80%. That gap is why Forge validates locations before turning them into links.

| Rule and source line on 12 cases | True positives | False positives | False negatives | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| Static tools | 6 | 1 | 2 | 85.7% | 75.0% | 80.0% |
| Base Qwen | 2 | 6 | 6 | 25.0% | 25.0% | 25.0% |

Once a fix is proposed, the question changes from where the issue is to whether the new behaviour is correct. In four security cases, independent Docker checks rejected every original implementation and accepted every reference repair. Three of the four model proposals passed. The fourth preserved the faulty path handling, which the check caught. The three accepted proposals covered Python JSON handling and TypeScript input and property handling. Both TypeScript repairs also went through type checking.

#### Refactoring without changing the caller’s data

We saw a subtler case in the [refactoring experiment](scripts/eval_refactoring.py). Across eight functions, the number of decision points fell from 39 to 19 and mean maximum nesting fell from 2.75 to 1.62. All eight passed the hidden tests, yet a closer look at `merge_intervals` showed that it modified the caller’s input. A check on the return value alone would miss that side effect.

The original implementation copies each interval before sorting. The proposed version sorted the argument in place. A deliberately unsorted input makes the side effect easy to observe. This additional assertion illustrates the contract we want to preserve.

```python
from copy import deepcopy

intervals = [[5, 7], [1, 4], [3, 6]]
before = deepcopy(intervals)
assert merge_intervals(intervals) == [[1, 7]]
assert intervals == before
```

The second assertion checks a property the caller can observe after the function returns. In the workspace, it belongs alongside the return-value tests when reviewing a refactor that changes how a collection is handled.

## Platform, DevOps and real-world execution

[Run locally](#run-locally) · [Task board walkthrough](#walk-through-a-task) · [Workspace guide](#workspace-guide) · [GitHub Actions](#github-actions) · [API reference](#api-reference)

### Walk through a task

![Forge showing the sample TypeScript project, file explorer, editor and assistant](assets/readme/workspace.png)

#### Check an answer against the repository

1. Click **Open folder**, choose [sample-frontend-app](sample-frontend-app) and open [TaskForm.tsx](sample-frontend-app/src/components/TaskForm.tsx) in Explorer. The screenshots use a copy named `task-board`.
2. Expand **Knowledge Base**, choose **Index** and wait for **Ready**. The panel displays the file, passage and vector counts for the saved revision.
3. Choose **Project** and ask the question below. **Current file** and **Files** narrow the scope. **Off** disables repository retrieval for the request.

> What is the initial priority in TaskForm? Give the value and the exact initialization line in one sentence.

![English chat showing Qwen's answer about the initial priority and its source links](assets/readme/answer.png)

The initial priority is **`medium`**. In the recorded session, clicking the first source opened lines 8–32, with the initial value on [line 10](sample-frontend-app/src/components/TaskForm.tsx#L10).

Now try a slightly different question, “Which priorities are allowed?” The component tells you what’s selected when the form opens. For the full list, follow its import to the [`Priority` union](sample-frontend-app/src/types.ts#L1), which defines `low`, `medium` and `high`.

![The editor opens the cited lines in TaskForm.tsx](assets/readme/source.png)

#### Turn a behaviour into a regression test

A source line settles the question about the default priority. To find out whether the task board selects the right items, we need to see what the helpers return.

Open [`buggyTaskLogic.ts`](sample-frontend-app/src/examples/buggyTaskLogic.ts) and choose **Quality → Scan quality**. In our run the scanner checked 12 files and reported no findings. Both helpers are valid TypeScript, so the useful question here is what happens when we pass them a mix of open and completed tasks.

| Function | Expected result | Result in the sample | Why the assertion matters |
|---|---|---|---|
| `selectCompletedTasks` | Task `a` | Task `b` | Both lists have length one. Comparing IDs catches the reversed predicate. |
| `countOpenTasks` | `1` | `2` | Counting every item includes the completed task. |

Choose **Unit** and **Generate tests**, then look at what the proposed assertions compare. Here’s the suite we used to check both behaviours, written to sit alongside the helpers as `buggyTaskLogic.test.ts`.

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

Once you’ve checked the imports and expected values, choose **Run tests** and approve the Docker run. With the assertions above, the first failure shows `b` where we expected `a`. The second shows a count of `2` because the helper counted both tasks.

In a working copy, change the first helper to filter on `task.completed` and the second to return `tasks.filter(task => !task.completed).length`. Save and rerun the same tests. Both should now pass, with the original inputs and expectations unchanged.

![Quality scan with the task helpers visible in the editor](assets/readme/quality.png)

### Workspace guide

The [editor](frontend/src/EditorWorkspace.tsx) keeps the file you’re working on in view as you move between the assistant and the bottom panel. For example, you can jump from a finding to the relevant line, edit the helper and inspect the next run without closing the conversation.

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

#### Choosing a search scope

The [Knowledge Base](frontend/src/components/KnowledgeBase.tsx) controls retrieval for saved chat and **Run agent**. Search reads files from disk, so save edits before asking about a change.

| Scope | Search boundary | Example |
|---|---|---|
| **Off** | Skip indexed retrieval for this request | Explain the snippet pasted into chat. |
| **Current file** | One open file | Where is `priority` initialised? |
| **Files** | Up to 24 selected paths, including documents | Compare `TaskForm.tsx` with `types.ts`. |
| **Project** | All eligible files in the active project | Which components call this helper? |

Use **Index** after edits to refresh changed passages. **Rebuild** regenerates the project index from the saved files. **Clear** removes the project's search data and leaves the working tree intact. **Attach project docs** filters the file picker to Markdown, plain text and reStructuredText.

### A repair traced through the API

The [end-to-end exercise](scripts/e2e_forge_path.py) used a disposable Git checkout. A pending change introduced division without a zero check. The recorded run predates the current routing policy and used the adapted reviewer. We ran model inference and Docker in separate stages to keep within the laptop’s memory budget.

| Stage | Observation |
|---|---|
| Review | The adapted reviewer returned after 38 seconds and raised no issue. |
| Test generation | The base model produced a regression suite in 53 seconds. |
| Debugging | V3 proposed an explicit zero check in 44 seconds. |
| Before the edit | Both existing tests passed. One of two generated tests failed. |
| Write request | The API returned HTTP 409 without approval. The approved replacement succeeded and retained a backup. |
| After the edit | Both existing tests still passed. The same generated test failed again. |

Inspecting the failing line explained why. The generated suite called `pytest.raises` without importing `pytest`. It also expected `ZeroDivisionError`, while the proposed guard raised `ValueError`. Adding the import would expose a second disagreement over the function’s contract. The developer has to choose which exception callers should handle, then verify the implementation and the test against that decision.

### GitHub Actions

The [CI workflow](.github/workflows/ci.yml) runs on pushes and pull requests with read-only repository permissions. The backend job compiles Python, runs pytest with coverage, exercises the security smoke checks and validates documentation links and the starter dataset. The frontend job runs Vitest with coverage and builds the TypeScript application. The workflow publishes `backend-coverage`, `security-smoke` and `frontend-dist`. [AI review](.github/workflows/ai-review.yml) uses a separately configured trusted runner.

For private CI reads in **Git & CI**, allow the repository in `FORGE_GITHUB_REPOSITORIES` and configure `FORGE_GITHUB_TOKEN` or authenticate locally with `gh auth login`.

#### Reviewing a real documentation change

We replayed the same README diff through the trusted AI review workflow. The [first run](https://github.com/moussa-mohand2005/forge/actions/runs/52141969543) raised three false alarms about links intentionally converted to plain text. The [review client](scripts/ci_ai_review.py) now labels diff lines with their new file positions, asks for a documentation-specific verdict and validates finding locations against the patch. The [second run](https://github.com/moussa-mohand2005/forge/actions/runs/52143568887) returned zero findings on that change.

A quiet result on a clean diff is only half the check. The [regression fixtures](backend/tests/test_ci_ai_review.py) also cover a broken `npm tset` instruction and a tax calculation with an incorrect sign. They exercise the review client’s handling of line numbers and verdicts. The manual workflow reads the pull request as data on a trusted runner, checks the requested head SHA and keeps pull request code out of the execution path.

To run this check, configure the `forge-ai-review` environment, a self-hosted runner labelled `forge-trusted-review` and the local model endpoint. Set the repository variable `FORGE_TRUSTED_AI` to `true`. Dispatch the workflow on the default branch with the pull request number and its 40-character head SHA. The workflow uploads `ai-review.json` as an artifact for 14 days. Regular CI runs independently of the local model.

### Checking the revision and planning deployment

A green build is useful only if it belongs to the revision you’re looking at. We checked this by opening a successful workflow run in Forge. With the repository, commit, workflow path and run ID aligned, the panel showed the result and three artifacts. Changing just the requested commit hid both. Forge also checks the repository allowlist before making a network request and discards late responses if you’ve since selected another revision.

The deployment plan depends on what’s in that checkout. For a Node web app, Forge suggested tests, a build and Docker. For a Python service, it offered container and Compose options. A library with only packaging metadata produced no deployment target. Each plan explains why the proposed commands apply and leaves publication to you.

### API reference

The local API base URL is `http://127.0.0.1:8000/api`. The running service exposes [interactive documentation](http://127.0.0.1:8000/docs) and the [OpenAPI schema](http://127.0.0.1:8000/openapi.json). The examples below use PowerShell 7 from the repository root.

#### Inspect the sample without inference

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

#### Retrieve source lines directly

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

#### Run a specialist with the selected evidence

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

#### Endpoint directory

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

## Reproducibility and conclusions

[Run locally](#run-locally) · [Configuration](#configuration) · [Repository layout](#repository-layout) · [Verify the installation](#verification) · [Reproduce the retrieval study](#reproduce-the-retrieval-study) · [Experiment sources](#engineering-report-and-experiments) · [Bibliography](#bibliography)

### Run locally

On Windows, the [PowerShell launcher](scripts/start-forge.ps1) starts Qwen, the API and the editor on the loopback interface. Start PostgreSQL separately before launching Forge. The commands below use PowerShell 7.

| Component | Reference setup | Purpose |
|---|---|---|
| Development tools | Git, Python 3.13, Node.js 22 and npm | Backend, frontend and TypeScript analysis |
| Storage | PostgreSQL with pgvector | Projects, conversations, source passages and vectors |
| Inference | llama.cpp `b10999` and Qwen2.5-Coder-7B-Instruct Q4_K_M | Local generation on CPU with a 4.68 GB model file |
| Search | BGE-small-en-v1.5, INT8 ONNX | Local 384-dimensional embeddings |
| Test execution | Docker Desktop with Linux containers | Python and TypeScript test environments |
| Specialist adaptation | Forge V3 F16 GGUF, 80.7 MB | Per-agent LoRA selection on the same base model |

The [quantisation comparison](#inference-and-performance-engineering) used a 16 GiB laptop. To leave room for the editor and Docker, the quickstart uses a 4,096-token context and one inference slot.

Run the commands in the same PowerShell session so the paths you set in one step carry over to the next. If you already have a checkout, start at step 1 from the repository root.

```powershell
git clone https://github.com/moussa-mohand2005/forge.git
Set-Location forge
```

#### 1. Prepare the application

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

#### 2. Prepare repository search

Repository search needs two things in place. A local encoder turns each passage into a vector, and pgvector lets PostgreSQL search those vectors. Install pgvector for your version of PostgreSQL, then run the commands below to download the encoder, enable the extension and check that they work together.

If your database role cannot enable extensions, ask a database administrator to run `CREATE EXTENSION IF NOT EXISTS vector` in `forg` and skip the `enable` command.

```powershell
& $py scripts/rag_infrastructure.py download
& $py scripts/rag_infrastructure.py enable
& $py scripts/rag_infrastructure.py check
```

The [download command](scripts/rag_infrastructure.py) verifies the tokenizer and ONNX weights against the [pinned SHA-256 digests](backend/app/rag_embeddings.py). The check encodes three documents and a query, then repeats the nearest-neighbour lookup in a temporary pgvector table. Look for `dimensions` equal to `384` and `top_document` equal to `Open a repository and read its Git history.`

#### 3. Start the model, API and editor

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

A response of `{"status":"ok"}` confirms that the API is up. Open **Model status** to see which model it can reach. If you trained V3 yourself, [Adapter export](#from-a-notebook-checkpoint-to-a-local-adapter) explains how to turn the checkpoint into the GGUF file the launcher expects.

#### 4. Enable test execution

At this point you can explore a project and ask questions about it. To run generated tests as well, start Docker Desktop and build the Python and Node images. The build downloads dependencies so that the tests themselves can run with networking disabled.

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

### Verification

Run the checks that match the part of the system you are working on. Offline scoring reads the published traces. A full retrieval run starts from the original study checkout.

#### Application checks

Run from the repository root with the virtual environment created in [Run locally](#run-locally). These commands cover application tests, the production build, security checks, dataset validation and documentation.

```powershell
& $py -m pytest backend/tests -q
& $py scripts/security-smoke.py
& $py scripts/verify_starter_dataset.py
npm --prefix frontend test
npm --prefix frontend run build
& $py scripts/check-doc-links.py
```

#### Offline retrieval scores

The [scorer](scripts/score_rag.py) uses the Python standard library and the saved results. It regenerates [`ragStudy.json`](frontend/src/ragStudy.json), which powers **Research Results**. This path runs independently of Qwen, PostgreSQL and Docker. An unchanged score produces an empty diff.

```powershell
& $py -m pytest backend/tests/test_rag_study.py -q
& $py scripts/score_rag.py
git diff -- frontend/src/ragStudy.json
```

#### Reproduce the retrieval study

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

### Troubleshooting

| Symptom | First check |
|---|---|
| Editor opens but generation fails | Inspect `/api/model/status` and verify the model path. Use `.\scripts\check-model-export.ps1 -Path $launch.ModelPath` to inspect the export. |
| Index remains partial | Run the infrastructure check against the same database as the API. Restart after enabling pgvector, then index again. |
| A cited line has moved | Save the file and refresh the index. Clearing a project index removes its stored retrieval data and leaves source files in place. |
| Run tests is unavailable | Inspect `/api/sandbox/docker/readiness` and build the image for the selected language. |
| CI status is unknown | Check the repository allowlist, read access, remote commit and workflow run for that commit. |

### Engineering report and experiments

The [62-page engineering report](rap/Forge.pdf) covers the design decisions and experiments in detail. To follow an individual result from its inputs to its score, start with the corresponding notebook, test case or saved run below.

| Topic | Evidence and entry point |
|---|---|
| Training | [QLoRA notebook](datasets/train-qlora.ipynb) · [V3 Unsloth notebook](datasets/train-qlora-unsloth.ipynb) |
| Baseline selection | [Qwen and Phi comparison](scripts/compare_models_agents.py) · [Baseline notebook](datasets/baseline-eval.ipynb) |
| Specialist behaviour | [Review diffs](scripts/evaluate_review_local.py) · [Agent routing](scripts/evaluate_section7_routing.py) · [Refactoring](scripts/eval_refactoring.py) |
| Model evaluation | [Final benchmark notebook](datasets/final-benchmark.ipynb) |
| Repository retrieval | [Saved runs](benchmarks/rag-study/) · [Regeneration](#reproduce-the-retrieval-study) · [Ranking runner](scripts/evaluate_rag.py) · [Scorer](scripts/score_rag.py) |
| Docker test execution | [Test cases](evaluation/section6/cases.json) |
| CPU performance | [Quantisation](scripts/measure_quantization.py) · [Batching](scripts/measure_cpu_batches.py) · [Latency](scripts/measure_latency_final.py) |
| Validation | [Isolation probes](scripts/verify_section6_isolation.py) · [Security checks](scripts/redteam_section9.py) · [Repair workflow](scripts/e2e_forge_path.py) |

For a training run, start with the preparation notebook for each source and check the split counts and digests in its manifest. Use the V3 selection limits in the training notebook, retain the validation-selected adapter and run the final benchmark with the same NF4 base on both routes. For deployment measurements, record the GGUF digest, llama.cpp build, adapter scale, context, thread count and cache policy alongside each timing. This keeps a change of model file distinguishable from a change of serving configuration.

### Conclusions

![Preparing the six datasets, training V3 on a Kaggle T4 and evaluating generated tests.](assets/readme/training-overview.png)

The GPU in this diagram belongs to the training stage. On a Kaggle T4, we trained V3 on 21,132 examples selected from 231,550 deduplicated training records. The 80.7 MB adapter is what carries that work into the local workspace.

The most consequential result of the study was the difference between writing a solution and writing a test. The same adapter that took fully passing suites from 15 to 36 on 50 functions also reduced general completion accuracy. That finding shaped the per-task routing policy. The retrieval experiment led to a similar decision about what to make visible. Since a high rank can still yield an incorrect citation, Forge gives the developer a direct path from an answer to the line that supports it.

![Forge connects repository search, Qwen, the specialist agents and approved tests.](assets/readme/workspace-flow.png)

Back at the task board, llama.cpp serves Qwen on the CPU. The review specialist uses the base model to inspect the diff, the test-generation specialist can draw on V3, and Docker runs the approved suite. For the bug we started with, the decisive assertion is still the one that checks whether the helper returned task `a`.

### Bibliography

The numbering matches the engineering report. Each note identifies how the source informs Forge and points to the corresponding implementation or experiment. [Annotated references in the report](rap/Forge.pdf)

#### Models, training and benchmarks

| Ref. | Source | How Forge uses it |
|---:|---|---|
| 1 | [Hui et al., Qwen2.5-Coder Technical Report (2024)](https://arxiv.org/abs/2409.12186) | We selected Qwen2.5-Coder-7B-Instruct as the shared base for all six agents. Table 16 provides published 7B and 32B comparisons. Our own local comparison uses the quantised 7B export and identical CPU conditions for both baselines. [Model selection](#model-selection-and-baseline-study) |
| 2 | [Microsoft Research, Phi-4-Mini Technical Report (2025)](https://arxiv.org/abs/2503.01743) | Phi-4-Mini is the smaller baseline. Both models passed the eight execution exercises. The comparison also measures memory usage and how closely each model's outputs agree with the specialist references. [Model selection](#model-selection-and-baseline-study) |
| 9 | [Hu et al., LoRA (2022)](https://arxiv.org/abs/2106.09685) | The learned update uses two low-rank matrices per target projection. V3 exports the resulting adapter separately as GGUF. The local server uses the selected adapter scale for each request. [Adapter policy](backend/app/model_adapters.py) |
| 10 | [Dettmers et al., QLoRA (2023)](https://arxiv.org/abs/2305.14314) | The Kaggle runs keep the 4-bit NF4 base frozen and optimise the adapter. Forge's V3 uses rank 16 and covers seven projections per layer. [V3 notebook](datasets/train-qlora-unsloth.ipynb) |
| 11 | [Chen et al., HumanEval (2021)](https://arxiv.org/abs/2107.03374) | We run tests against generated Python completions over 164 tasks, and compare greedy pass@1 and five-sample pass@5. This measures how well V3 retains general coding ability. [Final benchmark](datasets/final-benchmark.ipynb) |
| 12 | [Austin et al., MBPP (2021)](https://arxiv.org/abs/2108.07732) | We use 257 sanitised Python problems as a second executable benchmark. The table reports greedy pass@1 on the split used in this project. [Benchmark results](#how-the-benchmarks-shaped-the-routing-policy) |
| 13 | [ggml-org, llama.cpp b10999](https://github.com/ggml-org/llama.cpp/releases/tag/b10999) | We serve the GGUF base on the local CPU and load the optional V3 adapter. The app checks the model server and selects the adapter explicitly, so one model server supports multiple task routes. [Local launcher](scripts/start-forge.ps1) |

#### Data for the six specialists

| Ref. | Source | How Forge turns the data into a task |
|---:|---|---|
| 3 | [Pan et al., SWE-Gym (2025)](https://arxiv.org/abs/2412.21139) | The debugging task uses a repository identifier and issue as context, with an upstream patch as the target. That gives the model examples of what to repair and how to express the change. [Preparation notebook](datasets/debugging/prepare-debugging.ipynb) |
| 4 | [Takizawa, github-codereview](https://huggingface.co/datasets/ronantakizawa/github-codereview) | The review task uses changed lines and comments. Clean changes help represent when a diff can pass without a finding. The application still routes reviews to the base model, following the labelled regression exercise. [Preparation notebook](datasets/code-review/prepare-code-review.ipynb) |
| 5 | [Ding et al., PrimeVul (2024)](https://arxiv.org/abs/2403.18624) | We rebuilt the analysis corpus from vulnerable and repaired C/C++ functions. Held-out projects are separated from training. The final comparison uses 100 vulnerable and 100 fixed functions and reports F1. [Dataset builder](datasets/code-analysis/build_from_primevul.py) |
| 6 | [Jain, Synnaeve and Rozière, TestGenEval (2024)](https://arxiv.org/abs/2410.00752) | Source files and their real tests establish the desired test output during training. Forge also runs a separate experiment where both routes generate tests for the same 50 correct implementations. [Preparation notebook](datasets/test-generation/prepare-test-generation.ipynb) |
| 7 | [Husain et al., CodeSearchNet (2019)](https://arxiv.org/abs/1909.09436) | We use the Python subset. For the documentation task, the input is the function with its original docstring removed, and that docstring becomes the target. [Preparation notebook](datasets/documentation/prepare-documentation.ipynb) |
| 8 | [Westenfelder, NL2SH-ALFA](https://huggingface.co/datasets/westenfelder/NL2SH-ALFA) | A natural-language request maps to one Bash command. Syntax checking filters the examples while keeping the training-data preparation free from command execution. [Preparation notebook](datasets/devops/prepare-devops.ipynb) |

#### Retrieval and execution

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
