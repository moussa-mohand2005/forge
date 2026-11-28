# Fine-tuning data sources per agent (2026-11-07)

Goal: for each of the six specialist agents, a **performance-improving**,
license-checkable dataset, favouring **execution-verified** data (fixes that
pass tests, tests that run) over scraped/auto-labelled data, which is the main
way bad data *degrades* a small model. Platform targets Python/TS, and the
training policy caps records at **2,048 tokens** and trains on the assistant
answer only — repo-context datasets (SWE-bench family) often exceed that and
must be trimmed or sampled.

## Per agent

### 1. Debugging (failure + evidence → root cause + fix)
- **Primary — SWE-Gym**: 2,438 real Python task instances with executable
  environments + unit tests; fine-tuning on it gave up to +19% resolve rate on
  SWE-bench. Python, execution-verified. Repo context is large → trim to fit 2,048.
- **Scale — SWE-smith**: 50k instances across 128 repos; its Qwen2.5-Coder
  fine-tune hit 40.2% pass@1 on SWE-bench Verified; freely usable (incl. commercial).
- **Lightweight — RunBugRun**: ~450k small buggy/fixed pairs (8 langs incl.
  Python), fully executable with bug-type labels. Great for short, in-budget
  fixes; competition-style code (less "real-world" than SWE-Gym).

### 2. Code Review (change/diff → verdict, findings, tests to add)
- **Primary — CodeReviewer (Microsoft)**: ~118k multi-language pre/post-review
  snippets + review comments; **project-level split** (avoids leakage). The
  standard public option; reformat to instruction→diff→comment.
- **Cleaner alternative**: the 2025 curated set (arXiv 2509.21170) of 12,881
  review instances filtered from a large raw pool (drops low-value comments).
- **CommitPackFT** (OctoPack): permissively-licensed, filtered commit→message
  pairs; useful for "explain/assess a change" framing.

### 3. Code Analysis (correctness/security/maintainability findings)
- **Primary — PrimeVul**: 6,968 vulnerable + 228,800 benign functions,
  **label-clean** (built to fix the noise problem), 140 CWEs. Expect realistic
  (low) scores — that is honest signal, not failure.
- **CleanVul**: 8,198 functions, ~90.6% label correctness (LLM-filtered commits).
- **ReposVul**: repository-level, 85–90% checked accuracy (C/C++/Java/Python).
- **Avoid as-is**: BigVul / Devign / CVEfixes (35–61% false-positive labels) and
  DiverseVul (~60% accurate) — they will teach wrong labels.

### 4. Test Generation (code/behavior → focused tests)
- **Primary (Python) — TestGenEval**: 68,647 human-written tests from 1,210
  file pairs across 11 maintained Python repos; execution/coverage metrics.
  Real and runnable — matches the Docker test-validation path.
- **TestEval**: function-level Python, targeted-coverage framing (close to the
  agent's focal-method use).
- **methods2test** (`andstor/methods2test_small` on HF): 780k Java focal→JUnit
  pairs. Java only; one cleaned subset reports ~17.8% vacuous tests → filter
  empty/assertion-free tests before use.

### 5. Documentation (code → accurate docs, no invented APIs)
- **Primary — Code2Doc**: 13,358 high-quality function→documentation pairs,
  explicitly filtered for CodeSearchNet's noise. Cleanest option.
- **The Vault**: cleaning toolkit applied to The Stack, 10 languages (scale).
- **GH_text2code**: ~2M docstring↔code from The Stack (Py/Java/JS/Go).
- **CodeSearchNet**: the 2M-pair baseline but 15–25% near-duplicate leakage →
  only with aggressive dedup/cleaning.

### 6. DevOps (NL → bash / CI / infra)
- **Primary — NL2SH** (`westenfelder/NL2SH`): 40,939 training + 600 manually
  verified instruction→command pairs; ships a 95%-confidence functional-
  equivalence checker. Strongest, recent bash option.
- **InterCode-ALFA**: Docker-based bash/SQL/Python tasks with output + checksum
  validation — good for execution-verified samples.
- **nl2bash**: the smaller original (you already have a cleaner for it).
- **Dockerfile / GitHub Actions / IaC**: no good ready dataset found — mine
  permissively-licensed `.github/workflows` and Dockerfiles from The Stack and
  validate (build/lint) before using.

## Quality rules (so data helps, not hurts)
- Prefer **execution-verified** samples; for review/analysis, prefer human or
  test-grounded labels over auto-labels.
- **Decontaminate** against your own held-out Test and public benchmarks
  (n-gram + a Test Leakage Index); evaluate on a contamination-free benchmark
  (e.g. LiveCodeBench), not just HumanEval. High HumanEval + low contamination-
  free score = leakage, not skill. (XCoder, EMNLP 2024.)
- Check the **license** of every source before training (permissive only).
- Clean: dedup, drop empty/tautological targets, keep ≤2,048 tokens, assistant-
  answer-only loss, balance across the six agents (√-weighting so the weakest
  isn't drowned).

## Suggested start
Take **one execution-verified source per agent** at small, clean scale
(≈500–1,000 records), run the Baseline→fine-tune→eval loop, measure per-agent
gain/regression on the held-out Test, then scale only the sources that helped.
This catches a harmful source early instead of after a large, expensive run.

## Sources
- SWE-Gym — https://arxiv.org/pdf/2412.21139
- SWE-smith — https://github.com/SWE-bench/SWE-smith , https://arxiv.org/pdf/2504.21798
- RunBugRun — https://arxiv.org/pdf/2304.01102 , https://github.com/giganticode/run_bug_run
- CodeReviewer fine-tuning — https://arxiv.org/html/2411.10129v1 ; curated review set — https://arxiv.org/pdf/2509.21170
- PrimeVul / label-noise audit — https://www.alphaxiv.org/abs/2403.18624 ; CleanVul — https://arxiv.org/pdf/2411.17274 ; ReposVul — https://arxiv.org/pdf/2401.13169 ; DiverseVul — https://surrealyz.github.io/files/pubs/raid23-diversevul.pdf
- TestGenEval — https://arxiv.org/abs/2410.00752 ; TestEval — https://arxiv.org/pdf/2406.04531 ; methods2test — https://huggingface.co/datasets/andstor/methods2test_small
- Code2Doc — https://arxiv.org/pdf/2512.18748v2 ; The Vault — https://arxiv.org/pdf/2305.06156v1 ; GH_text2code — https://huggingface.co/datasets/blindsubmissions/GH_text2code ; CodeSearchNet — https://huggingface.co/datasets/code_search_net
- NL2SH — https://github.com/westenfelder/NL2SH , https://fugumt.com/fugumt/paper_check/2502.06858v1_enmode
- Code instruction-tuning data quality / decontamination (XCoder) — https://arxiv.org/html/2409.03810v1
