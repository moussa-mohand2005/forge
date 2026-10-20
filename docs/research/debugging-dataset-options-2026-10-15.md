# Debugging dataset selection research — 2026-10-15

Scope: web research only, focused on the currently active Debugging agent, not a replacement for all six agents' task datasets. No new dataset payload downloaded or executed, no training. Prior preparation work is paused at the user's request; this research does not certify unfinished preparation changes.

## Selection requirements

1. Include actual buggy code and the intended fixed code/patch, not an issue-only prompt. For repository tasks, original source/commit must be recoverable and supplied through context or tools.
2. Execution evidence: reproduce failure before repair and success afterward, with regression tests where available. A dataset card's claim is not our own successful reproduction.
3. Fit the pinned Qwen chat-template's complete input + answer within 2048 tokens, without truncation, for the initial two-T4 setup. Language/character lengths and another tokenizer's cached counts are insufficient.
4. Match task granularity: fixing a short standalone program is not the same as finding/fixing a multi-file repository issue. Improving the former does not guarantee the latter.
5. Preserve independent splits; additionally check problem families, near-duplicate code, users/trajectories, repositories and shared CodeNet origins for leakage. Never mix a benchmark's evaluation examples into training.
6. Favor runnable Python initially, accessible versioned artifacts, bounded setup/storage cost and documented provenance. Record upstream license/terms without assuming a dataset wrapper's license covers all underlying code.

These are hard filters and qualitative comparisons, not fabricated numeric quality scores. A larger corpus is not automatically a better one.

## Candidates

### RunBugRun — first candidate for a compact, executable repair pilot

Official repository describes the revised version as >700,000 short executable buggy/fixed pairs across nine languages, including Python/JavaScript, with tests, bug labels, a sandbox execution infrastructure and predefined splits. SQLite schema explicitly contains buggy_code, fixed_code, problem_id, runtime_errors and split. Release v2 lists a 115 MB compressed SQL dump; decompressed storage was not measured. The older paper's 450,000/eight-language count refers to an earlier version, not the current README.

Suitability inference: direct code-to-code pairs and short programs make this a better starting format than the existing issue-only representation for a short-context repair experiment. Still must measure Qwen token lengths, inspect Python coverage, deduplicate by problem/family and rerun tests in isolation. Limitations: competitive-programming origin, not production repository fixes; many examples/solutions share problems, and not all records are necessarily eligible (`active`, split and tests must be checked). Do not train on all 700k.

Sources: https://github.com/giganticode/run_bug_run ; https://github.com/giganticode/run_bug_run/releases/expanded_assets/v2 ; https://arxiv.org/abs/2304.01102

### FixEval — alternate executable short-program source

Official code supplies Python and Java buggy-to-fixed datasets, including variants with verdict information, predefined train/valid/test files and execution-based testing infrastructure. Its competitive-programming/CodeNet origin is similar to RunBugRun, so combining them blindly risks duplicate problems/submissions rather than new coverage. Preprocessed Python download is linked through Google Drive; actual payload availability was not tested. Reasonable backup candidate, not an automatic independent evaluation set for RunBugRun.

Source: https://github.com/FixEval/FixEval_Official

### SWE-smith-py — strongest candidate here for a later repository-agent expansion

Current Python card lists 50,908 task instances from 131 repositories, executable environments, patches, tests and image names. The older aggregate SWE-smith card recommends language-specific datasets since December 2025. Prefer the Python card rather than confusing the older 50,137-paper count or 59,136 aggregate rows with current Python data.

Suitability inference: more repository variety and runnable environments support the final repository-level agent objective. Limitations: source retrieval/tool interaction and environment setup still required; simply converting problem_statement→patch repeats the current preparation mistake. Raw samples and trajectories are not guaranteed to fit 2048 tokens. Many tasks are generated mutations; their distribution differs from human issues. Tool trajectories need correct message/tool supervision, not flattening and truncation.

Sources: https://huggingface.co/datasets/SWE-bench/SWE-smith-py ; https://huggingface.co/datasets/SWE-bench/SWE-smith/raw/main/README.md ; https://swesmith.com/guides/train_swe_agent/

### SWE-Gym — retain as real-world repository material, repair preparation first

Official project has 2,438 real Python tasks with repository/runtime environments and tests. This is already the source of our Debugging examples. The dataset itself is not designed to imply that a bare issue→patch conversion provides sufficient model input. Current local findings establish a missing structured-context preparation step and eight inspected cases whose original raw patches passed applicability while trimmed versions failed; this does not establish that all upstream labels are bad or that this is the sole cause of model quality failures.

Recommendation: retain original SWE-Gym, raw patches and epoch-one artifact. Use a small source-grounded set later to test transfer to real repositories; do not discard all existing data merely because a different training source is available.

Sources: https://github.com/SWE-Gym/SWE-Gym ; https://arxiv.org/abs/2412.21139

### CommitPackFT — useful supplementary code editing, not verified bug repair

Contains original and new file contents plus instruction-like commit messages and repository/license metadata, including Python, JavaScript, shell and other languages. This aligns with general code editing and can be relevant to other agents. Not every commit is a bug fix; the documented schema does not supply a passing/failing test harness. Apply a bug-fix filter and independent validation rather than treating all examples as verified repairs.

Sources: https://huggingface.co/datasets/bigcode/commitpackft ; https://github.com/bigcode-project/octopack

### CodeXGLUE code refinement — not the first choice for current Python debugging

Compact buggy/fixed Java methods; small Train 46,680 and medium Train 52,364 according to the card. Variables/method names are abstracted. Easy code-pair format but Java-only, limited application context and no per-example runnable tests in the documented schema. Useful for a Java-specific refinement study, not the preferred answer to this project's immediate Python repair failure.

Source: https://huggingface.co/datasets/google/code_x_glue_cc_code_refinement

## Evaluation-only candidates

- HumanEvalPack/HumanEvalFix: Python subset has 164 test examples with buggy solutions and tests. Good bounded code-repair evaluation, NOT training data if used for reporting. Widely public benchmark: possible pretraining contamination limits conclusions.
- PyBugHive: official repository describes 149 manually validated real bugs across 11 Python projects, original/fixed versions and install/test instructions. Useful for external repository-level testing, but environment burden and possible repository overlap must be checked. Keep out of training when reserving it as a benchmark.
- BugsInPy: real Python benchmark with 493 bugs in the original publication. Environment reproducibility needs checking; not automatically a large ready-to-train SFT corpus.

Sources: https://huggingface.co/datasets/bigcode/humanevalpack ; https://github.com/bigcode-project/octopack ; https://github.com/pybughive/pybughive ; https://github.com/soarsmu/BugsInPy

## Recommendation and acceptance gate

First inspect a bounded Python Train sample from RunBugRun and its exact test linkage/partitioning. Require the original program to fail at least one corresponding test and the fixed one to pass the selected test suite in isolation; budget the complete prompt+answer under the pinned tokenizer. Consider an initial 1,000–3,000 retained training examples only as a proposed experiment size, not an available/verified count. A valid new split and source hashes must be frozen before training. Run the same base-versus-adapter evaluation before/after, holding final Test out of training and epoch selection.

Then validate transfer to held-out, source-grounded real repository tasks using SWE-Gym or SWE-smith-py. A successful RunBugRun pilot would establish short-program repair gains only. If the non-negotiable immediate target is repository-level autonomous repair rather than short snippets, keep SWE-Gym/SWE-smith-py as the primary source and invest first in source/tool-context preparation and execution environments instead.

No improvement percentage, guaranteed T4 fit, retained-record count or training time is established by this literature/dataset-card review. Do not change the active bundle, download the entire corpora, or begin training solely on this recommendation.
