# Dataset cards — overlap-screened local bundle, 2026-10-13

This document describes `datasets/training-overlap-screened-20261013`, not the older archives or the synthetic eight-example starter dataset. It records eight artifacts and seven tasks with nonempty Train splits. It does not grant manual semantic approval or authorize training. The profile and repair report retain `training_approved=false`.

Manifest SHA256: `aa924c323632bdd3265b62263515618c3c60678f9829a69d46771f86ecca4392` (checked against local bytes). Archive SHA256 values below are the identities declared by that manifest and corroborated by the local profile; this documentation task did not independently rehash all ZIPs.

## Evidence and interpretation

Paths in this document are relative to the workspace root `C:/Users/LENOVO/Downloads/project Pr lotfi`.

- Current counts, archive names, hashes and token policy: `datasets/training-overlap-screened-20261013/manifest.json`.
- Full per-split languages, sources, tokens and readiness flags: `docs/pre-finetuning-profile-overlap-20261013/profile.json`.
- Current exclusions: `datasets/training-overlap-screened-20261013/overlap-repair-report.json` and `quarantine.jsonl`; explanation and verification scope: `docs/overlap-repair-20261013.md`.
- Declared upstream URLs, revisions and license triage: `training/pipelines/source-provenance-catalog.json`; historical source registry: `datasets/manifest.json` and `datasets/agents/*.md`.
- Earlier contract repair and sampled semantic exclusions: `docs/dataset-blocker-repair-2026-10-12.md`, `docs/semantic-resolution-20261012/README.md`, and their referenced ledgers. CVE limitations: `docs/pre-finetuning-cve-audit-20261012.md`.
- Local producer text inspected for origin/contract mapping: `training/build_final_datasets.py`, `training/repair_dataset_blockers.py`, `training/colab/build_code_review_notebook.py`, and the documentation/debugging/Methods2Test cleaners. These were read as text, not executed.

All upstream links and revisions below are **locally declared provenance**, not fresh remote verification or proof that each retained row matches that revision. Historical agent docs include stale download/pilot statements; current counts come from the active manifest/profile. Named upstream origins do not fill absent row-level source fields. Language names are recorded metadata, not a new code-language validation; `rb`, `.cs`, `ruby`, and `csharp` are not silently normalized here.

## Shared inclusion, quarantine and license policy

The immediate parent is `datasets/training-semantic-screened-20261012`, manifest SHA256 `efb307c99ff25479959a1591481024ff1f54bdcd2d4bca38744e6c791f8bfe50`. The overlap step retained 459,713 of its 580,617 rows and quarantined 120,904. All 58,523 Test rows were preserved. No retained targets, messages, metadata, IDs or splits were changed in this step. All older archives and prior quarantine decisions remain preserved.

`connected_group_heldout_conflict` excludes rows in lower-priority original splits of connected overlap/provenance/repository groups: Test > Validation > Train, without moving rows. `source_training_approval_pending` excludes remaining pending Train supervision. These reasons are inclusion decisions, not proof that the quarantined answers are wrong. The local report records zero remaining known audited overlap pairs, and independent verification records known normalized repository/exact-input separation. This does not establish universal near-clone/fork recall or absence of all external benchmark contamination.

Earlier whole-record token filtering, missing-repository exclusions and sampled semantic quarantines remain inherited. In particular, the earlier repair removed 38,038 Comment Generation and 33,529 Diff Quality rows with missing repository provenance; it did not invent that metadata. The semantic screening stage quarantined 59 sampled rows across tasks, including uncertain cases. Those historical counts must not be added to the current-step counts as if they shared one denominator, or interpreted as corpus error rates.

The user's policy remains license review **not required** (`license_review_required=false` in the active manifest; the requested `license_required=false` intent). No new legal approval gate is introduced. Every active artifact still has license status `review_required` and `license_evidence_present=false`. Source-level license declarations below are informational, not clearance for extracted repository/file content. The older pipeline README/catalog's approval-oriented defaults are not substituted for this bundle's explicit policy.

For all seven tasks with Train rows, the profile's `eligible_flag_true` equals the retained count in each split, with `not_approved=0` under that flag calculation, and every semantic flag is `unspecified`. This is source/readiness eligibility, **not independently verified target correctness**, executable validation or manual semantic acceptance. Held-out rows remain held out regardless of their readiness flags. Code Analysis is the exception detailed below.

## Split inventory

Each archive is under `datasets/training-overlap-screened-20261013/` and contains `train.jsonl`, `validation.jsonl`, and `test.jsonl`, including the empty Code Analysis Train member.

| Artifact/task | Train | Validation | Test | Retained total | Current-step quarantine |
| --- | ---: | ---: | ---: | ---: | ---: |
| code-analysis | 0 | 2,171 | 1,374 | 3,545 | 11,926 |
| code-review-code-refinement | 49,421 | 5,620 | 6,111 | 61,152 | 4,611 |
| code-review-comment-generation | 5,546 | 1,074 | 610 | 7,230 | 554 |
| code-review-diff-quality | 23,177 | 2,434 | 4,052 | 29,663 | 1,698 |
| debugging | 756 | 31 | 11 | 798 | 48 |
| devops | 10,036 | 1,270 | 1,283 | 12,589 | 6 |
| documentation | 54,179 | 8,089 | 7,281 | 69,549 | 896 |
| test-generation | 213,557 | 23,829 | 37,801 | 275,187 | 101,165 |
| Total | 356,672 | 44,518 | 58,523 | 459,713 | 120,904 |

## code-analysis

Artifact: `code-analysis-training-ready.zip`.

Archive SHA256: `4b96a8419cc92800749319017c0435ef1604ce15c891d87298ab231e19a76955`.

Contract: pre-fix method code with explicitly missing surrounding file/dependencies → explanation of the recorded associated vulnerability. The assistant explanation is a candidate target, not evidence that the function is vulnerable. `code_after_for_review` is review material, not an automatically approved correction. Do not infer clean negatives, function-level vulnerability labels, line findings, CWE or severity from commit/CVE association alone.

Declared origin: CVEfixes, [release record](https://zenodo.org/records/13118970), revision `CVEfixes_v1.0.8`; local exported ancestor `datasets/agents/code-analysis/processed/cvefixes-15554-clean.jsonl` and its raw-directory ZIP copy. The raw-directory file is a cleaned export, not an independent original database. The user confirmed the original Colab/Drive database and exporter are lost; the historical registry's word “approved” does not establish semantic approval. Do not request those lost artifacts repeatedly or manufacture replacement labels.

Train/Validation/Test: **0 / 2,171 / 1,374**. All 3,545 retained rows are `semantic_review=pending`, `training_ready=false`, and have zero eligible flags; preparation flags describe packaging only. These are held-out provenance candidates, **not security ground truth**, and must not automatically enter security scoring or CVE training.

Current quarantine: 929 `connected_group_heldout_conflict` plus 10,997 `source_training_approval_pending` = 11,926. All 11,909 parent Train rows were excluded; the total quarantine also includes 17 Validation rows. Pending held-out rows were preserved without promotion.

Profile: row-level source `unknown` for all 3,545. Language metadata spans Ruby, C, JavaScript, PHP, C++, Objective-C, Go, Python, Lua, SQL, TypeScript, Java, C#, Rust, Scala, CoffeeScript, Swift, plus held-out Markdown, PowerShell and HTML; exact split counts and spellings remain in the profile. These labels do not validate function/CVE attribution. Rendered-chat tokens: 88–2,034.

License declaration: `CC-BY-4.0_for_dataset_included_repositories_separate_review`; catalog status `dataset_license_identified_repository_review_required`. Dataset attribution scope and individual repository/file rights remain distinct and unresolved locally.

## code-review-code-refinement

Artifact: `code-review-code-refinement-training-ready.zip`.

Archive SHA256: `04fbe729a789b49494d57fb56fd99daf5ad5872d40e61df7d2ac3f8a425b5699`.

Contract: original source text (`oldf`) plus review comment → **revised diff excerpt in the source dataset format**, preserving diff markers/context, not a complete file. The earlier repair removed answer-revealing `Change context` and corrected the instruction while preserving original assistant targets. The upstream `new` target must not be represented as a reconstructed full file. Correct format alignment does not prove the change is correct, complete or runnable.

Declared origin: CodeReviewer [Zenodo record 6900648](https://zenodo.org/records/6900648), revision `zenodo-record-6900648`; original archive `datasets/agents/code-review/raw/Code_Refinement.zip`, processed ancestor `code_refinement-clean.zip`. The catalog ID is `codereviewer-refinement`, while the historical registry uses `codereviewer-code-refinement`; these are local naming differences, not independent sources. Old/original source fields describe pre-change input, not a second authoritative revision or semantic verdict.

Train/Validation/Test: **49,421 / 5,620 / 6,111**; semantic flag `unspecified` for all 61,152. Current quarantine: 4,611 `connected_group_heldout_conflict`; inherited sampled exclusions remain in force.

Profile: all row-level sources `unknown`. Languages as recorded: `python`, `go`, `rb`, `php`, `java`, `cpp`, `.cs`, `javascript`, `c`; no inferred TypeScript coverage. Rendered-chat tokens: 96–2,031. Shared readiness limits apply.

License declaration: `source_specific_review_required`; catalog status `record_and_repository_provenance_map_required`. Zenodo identity alone does not clear all extracted code/comment scopes.

## code-review-comment-generation

Artifact: `code-review-comment-generation-training-ready.zip`.

Archive SHA256: `1df555dc6493ea9738c186bc72e143905b5064e80a9b4cf436561c8781504d7b`.

Contract: original source text (`oldf`) plus patch/hunk → source review comment (`msg`/`comment`). Source comments are candidate supervision, not guaranteed technical findings or proof of a bug. “Original code” means the old source input from the upstream record.

Declared origin: CodeReviewer [Zenodo record 6900648](https://zenodo.org/records/6900648), revision `zenodo-record-6900648`, catalog ID `codereviewer-comment-generation`; raw `datasets/agents/code-review/raw/Comment_Generation.zip`, processed ancestor `comment_generation-clean.zip`.

Train/Validation/Test: **5,546 / 1,074 / 610**; semantic flag `unspecified` for all 7,230. Current quarantine: 554 `connected_group_heldout_conflict`. Earlier missing-repository and sampled uncertain-case exclusions are preserved; repository ownership was not guessed.

Profile: all row-level sources `unknown`. Recorded languages across the artifact: `rb`, `javascript`, `python`, `go`, `.cs`, `cpp`, `c`, `java`, `php`; split-specific coverage differs. Rendered-chat tokens: 86–2,047. Shared readiness limits apply.

License declaration: `source_specific_review_required`; catalog status `record_and_repository_provenance_map_required`. Repository/file code and review-comment scope remain unresolved locally.

## code-review-diff-quality

Artifact: `code-review-diff-quality-training-ready.zip`.

Archive SHA256: `31a5a82daa156a082f28474048e368b6e6bb32f70dcd376b382e6318b677bf6f`.

Contract: original source text (`oldf`) plus patch → only the numeric source label `0` or `1` (`y` upstream). The label is **opaque**: no verified positive/negative polarity, high/low quality, bug or security interpretation is asserted. The earlier repair replaced the unsupported high/low-quality instruction without flipping labels. Label preservation and exact-label scoring would measure source-label reproduction, not proven software quality. Boolean labels are not the numeric-label contract.

Declared origin: CodeReviewer [Zenodo record 6900648](https://zenodo.org/records/6900648), revision `zenodo-record-6900648`, catalog ID `codereviewer-quality`; raw `datasets/agents/code-review/raw/Diff_Quality_Estimation.zip`, processed ancestor `diff_quality-clean.zip`. Although the agent registry also lists this source for Code Analysis, this bundle keeps it as its own review-label artifact; it does not turn these labels into CVE supervision.

Train/Validation/Test: **23,177 / 2,434 / 4,052**; semantic flag `unspecified` for all 29,663. Current quarantine: 1,698 `connected_group_heldout_conflict`. Earlier missing-repository, token-overflow after instruction repair, and sampled language-metadata mismatch exclusions remain inherited; none establishes label polarity.

Profile: all row-level sources `unknown`; recorded languages `javascript`, `python`, `java`, `rb`, `go`, `php`, `.cs`, `cpp`, `c`. Rendered-chat tokens: 106–2,048. Shared readiness limits apply.

License declaration: `source_specific_review_required`; catalog status `record_and_repository_provenance_map_required`. Extracted code and source label provenance remain separate from licensing clearance.

## debugging

Artifact: `debugging-training-ready.zip`.

Archive SHA256: `337bd7ce05d2f5714f359974b2c2c99969767c2caae6be2263170c37b09e9724`.

Contract: issue/problem statement, repository/base-commit context and partial pre-fix excerpts → unified fix patch. Partial excerpts do not imply complete repository context; a reference patch is not proof that it applies or passes tests. Test patches in metadata are not an executed correctness result.

Declared origin: [SWE-Gym](https://huggingface.co/datasets/SWE-Gym/SWE-Gym), revision `bb94ed9e39bbeb96a7fcbfb533b80f25a7fd59cb`; raw `training/real-data/raw/swe-gym/train-00000-of-00001.parquet`, processed ancestor `datasets/agents/debugging/processed/swe-gym-debugging-clean.zip`. Historical upstream descriptions call this a Python corpus; that does not repair absent row language metadata. BugsJS is an evaluation-only source, not part of this artifact's declared training lineage.

Train/Validation/Test: **756 / 31 / 11**; semantic flag `unspecified` for all 798. Current quarantine: 48 `connected_group_heldout_conflict`; earlier token and sampled semantic exclusions remain inherited. The very small Test split limits evaluation precision.

Profile: language `unknown` and source `unknown` for every retained row. Rendered-chat tokens: 285–2,048. Shared readiness limits apply; no patch application or test execution is claimed.

License declaration: `MIT`; catalog status `review_required`. Upstream dataset declaration does not resolve every underlying repository/file scope.

## devops

Artifact: `devops-training-ready.zip`.

Archive SHA256: `b8b21a362d8979e7d206f5d18d0c8394b197c6a0c2abeff6b1c55adcafce9f2d`.

Contract: natural-language request → Bash command text. This is command-generation supervision, not authorization to execute commands or evidence of successful deployment. It provides no demonstrated PowerShell, GitHub Actions or general CI repair coverage.

Declared origin: [NL2Bash](https://github.com/TellinaTool/nl2bash), revision `d6b9f5bdff45621d190134e31ab63b7bf7002190`; raw `datasets/agents/devops/raw/nl2bash`, processed ancestor `datasets/agents/devops/processed/nl2bash-clean.zip`. BugSwarm's catalogued metadata/blocked checkout is not evidence of training pairs in this artifact.

Train/Validation/Test: **10,036 / 1,270 / 1,283**; semantic flag `unspecified` for all 12,589. Current quarantine: 6 `connected_group_heldout_conflict`; prior sampled command problems/insufficient-context exclusions are preserved.

Profile: all languages `bash`, all sources `NL2Bash`; per-example repository provenance is not thereby established. The manifest still reports 878 duplicate-input groups; known split separation does not imply within-split uniqueness or eliminate command-template similarity. Rendered-chat tokens: 53–358. Shared readiness limits apply; no commands were executed.

License declaration: `MIT_as_declared_by_repository`; catalog status `data_scope_review_required`. The historical registry specifically declares MIT for `data/bash`; broader content scope is not cleared by that statement.

## documentation

Artifact: `documentation-training-ready.zip`.

Archive SHA256: `7797f2813a787b4b159d7c59098adfa9beaa230ff8af7d572de11bf12f2b6db7`.

Contract: function code with target documentation removed → concise function documentation/docstring. It is function-level supervision, not full README or architecture generation. Target correctness, completeness and absence of all remaining answer cues are not manually approved across the corpus.

Declared origin: [CodeSearchNet](https://huggingface.co/datasets/code-search-net/code_search_net), JavaScript; catalog revision `not_pinned_in_existing_manifest`. Raw `datasets/agents/documentation/raw/javascript-train.parquet`, processed ancestor `datasets/agents/documentation/processed/javascript-documentation-clean.zip`. The separately catalogued Python source has revision `bd0cf261e357a3eb5c8fba490d23ec1a1cd59555`, but that pin must not be attributed to this JavaScript artifact or treated as evidence that Python rows are included.

Train/Validation/Test: **54,179 / 8,089 / 7,281**; semantic flag `unspecified` for all 69,549. Current quarantine: 896 `connected_group_heldout_conflict`; earlier token and sampled defect/insufficient-context exclusions remain inherited.

Profile: language `javascript` for every retained row; row-level source `unknown` for all rows despite the declared bundle origin. Rendered-chat tokens: 76–2,047. Shared readiness limits apply.

License declaration: `other`; catalog status `revision_and_file_review_required`. Exact JavaScript revision and extracted repository/file license scope remain unresolved locally.

## test-generation

Artifact: `test-generation-training-ready.zip`.

Archive SHA256: `2f54f2ed4e12a45249cba5701519303f63e010db1a13f46466670578f7c06266`.

Contract: Java focal method identifier/file and method code → source Java/JUnit test method. The original test body is candidate supervision; missing imports, fixtures, enclosing classes or runner configuration can prevent standalone compilation/execution. This does not provide demonstrated JS/TS/Vitest coverage or verified test adequacy.

Declared origin: [Methods2Test](https://github.com/microsoft/methods2test), revision `574b84b633eaaa0efb83afd80b29878a9537ed90`; raw `datasets/agents/test-generation/raw/methods2test` with LFS corpus, processed ancestor `datasets/agents/test-generation/processed/methods2test-clean.zip`. TestGenEval is reserved for evaluation. Local docs disagree on its URL (catalog: `codymlewis/TestGenEval`; agent/registry: `facebookresearch/testgeneval`); this task does not resolve that external benchmark identity or incorporate it into training.

Train/Validation/Test: **213,557 / 23,829 / 37,801**; semantic flag `unspecified` for all 275,187. Current quarantine: 101,165 `connected_group_heldout_conflict`; large exclusions reflect connected group separation, not 101,165 proven incorrect tests. Prior token and sampled defect/insufficient-context exclusions remain inherited.

Profile: language `unknown` and source `unknown` for every retained row. Declared Java/JUnit origin does not silently replace those unknowns. Rendered-chat tokens: 81–2,048. Shared readiness limits apply; no generated/reference tests were run.

License declaration: `MIT_repo_extracted_repositories_review_required`; catalog status `review_required`. Repository tooling license and rights to extracted project code/tests are distinct scopes.

## Token budget, sampling and evaluation boundaries

The active policy drops whole records above **2,048 total rendered-chat tokens**, including assistant targets; no truncation. Manifest counts cover all 459,713 retained rows with zero missing counts and zero over-budget rows. The profile identifies local `Qwen/Qwen2.5-Coder-7B-Instruct` tokenizer files, `add_generation_prompt=false`, `max_sequence_length=2048`, `truncation=false`, and chat-template SHA256 `cd8e9439f0570856fd70470bf8889ebd8b5d1107207f67a5efb46e342330527f`. File fingerprints remain in the profile. These are local preparation measurements; this documentation task did not load a tokenizer, retokenize, or establish another model/template's token budget. Formatter and assistant-only-loss correctness require their own evidence.

The profile's sampling proposal is explicitly `not_finalized_pending_quality_and_overlap`: task probability proportional to the square root of eligible Train count, deterministic within-task sampling, no Validation/Test weighting, and zero Code Analysis weight. Language balancing is not finalized by that profile. No final recipe or completed balancing is claimed here; parallel formatter/balance work must provide its own evidence.

`benchmarks/frozen-overlap-20261013/lock.json` binds an **80-example Test candidate**, 10 per artifact including all three review tasks, to this same manifest. Seed **42**; selection algorithm `sha256(seed\0dataset\0record_id)`, ascending min-k per dataset. The lock declares `baseline_executed=false`, `semantic_ground_truth=false`, `training_approved=false`, and `eligibility_status=pending_review`; sample SHA256 `f6a0d81c5980438c0c1746d921e39982ec74b92d9fc79bcdb221b007e6d280eb`. Source review material is retained, while inference input uses only system/user role/content, without assistant targets or extra target fields. The ten Code Analysis samples remain pending, not security scoring references. The freeze tool's own verification is Test-only and does not independently establish cross-split separation or token recount; those have separate bundle evidence.

The frozen candidate is not a baseline result, a completed quality benchmark or a training run. No model calls, network verification/downloads, dataset-code execution, training, or manual corpus-wide target approval were performed for these cards. This task creates only this document; code, data, configuration and checklists are outside its write scope.
