# Pre-fine-tuning preparation implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Track actual evidence, not implementation intent.

**Goal:** Complete the prerequisites for fine-tuning, without initiating training or claiming unresolved data quality is approved.

**Architecture:** Preserve existing bundles; audit the latest manifest-bound corpus across tasks and held-out splits, then derive a recoverable cleaned bundle only for evidenced conflicts. Freeze task/language sampling, tokenizer and experiment identities against the final manifest; establish a real baseline and GPU environment where available. Record unavailable external resources explicitly rather than inventing results.

**Tech Stack:** Existing Python, NumPy, SQLite, ZIP/JSONL, pytest, FastAPI, local Qwen runtime. No new framework choice or Git initialization.

**Spec:** User objective “افعل اي شيء يجب فعله قبل الفايتيونين”; sections 1–3 and baseline/evaluation/security prerequisites in checklist_llm_software_engineering_project_ar.md.

## Global constraints

- No actual fine-tuning in this preparation goal; no paid compute or publication without additional authority.
- Keep archives immutable, targets and original splits unchanged; uncertain is not incorrect.
- Keep 2,048-token drop policy and existing no-license-approval-required project policy.
- Token/schema gate is not semantic, leakage or training approval.
- Dataset code and commands are untrusted: do not execute them on the host.
- No Git repository exists; retain test/report evidence instead of commits and Git-only worktree scripts.

## Review focus

1. Prompt boilerplate must not create spurious source-code similarity.
2. Whitespace in string literals must not be collapsed into false exact equality.
3. Approximate candidate retrieval may miss matches: report limitations, never universal clearance.
4. Missing benchmark files or changed source hashes fail closed; partial output is not a passed audit.
5. Sampling must not consume Validation/Test or silently drop tasks/languages or training_ready=false flags.

## Task 1: Cross-source and benchmark overlap audit

**Files:** training/audit_pretraining_overlap.py; backend/tests/test_pretraining_overlap.py; docs/pre-finetuning-overlap-20261012/.
**Interface:** audit_bundle(bundle: Path, output: Path, benchmark_manifest: Path) -> dict; detect_overlaps(views) yields verified exact or >=0.90 token-5-shingle Jaccard pairs. Views carry dataset, record_id, split, kind and text. Compare source code across tasks, stripped input bodies and benchmark source files, without inserting answers into inputs.

- [x] Write regression fixtures for cross-task code, formatting variants/literal distinctions, empty/short inputs, near matches vs dissimilar code, benchmark-source contamination, changed hashes and existing output.
- [x] Run pytest backend/tests/test_pretraining_overlap.py -q and observe RED.
- [x] Implement deterministic 32-permutation/8-band MinHash candidate retrieval with exact Jaccard confirmation; SQLite-backed index, manifest/benchmark hashes, no silent candidate caps. Exact token sequences also compared without approximate retrieval. Save verified pairs and inclusion conflict IDs, not raw code in reports.
- [x] Run tests GREEN and full backend suite; run full current bundle audit, examine actual matches and explicitly report retrieval limits.
- [x] Independent review, fixes RED→GREEN, evidence and checklist updates.

## Task 2: Source semantics and eligibility

- [x] Audit full Code Analysis provenance/ground truth and source training_ready flags; validate only what available authoritative evidence supports. Source absence confirmed; all remain pending, no function-level approval inferred.
- [x] Derive immutable recoverable exclusions for verified contamination/eligibility defects, preserving held-out priority Test > Validation > Train and group consistency; full source/output accounting and token/schema/group verification. See docs/overlap-repair-20261013.md.

## Task 3: Balance, reproducibility and cards

- [ ] Count actual task/source/language distribution per split, token lengths and eligible flags. Choose deterministic training-only sampling/weights; document effects and unknown language separately.
- [ ] Pin existing local tokenizer file hashes, model identity and chat template with add_generation_prompt=False; verify training formatter/assistant mask without silent truncation.
- [ ] Create current dataset cards and frozen experiment configuration pointing to one final manifest; never mix old Test with new Train.

## Task 4: Real baseline and resource readiness

- [ ] Inspect model runtime/hardware/dependencies; choose Phi and verify official model metadata if resources permit; no fabricated evaluation if runtime unavailable.
- [ ] Freeze comparable evaluation cases for Qwen/Phi and Base/Fine-tuned, including code generation, completion, explanation, refactoring, bug detection and test generation. Use real semantic/executable scoring in isolation where possible, raw outputs and failure accounting.
- [ ] Run real baseline before training; configure training GPU dependencies and a bounded memory/smoke trial where authorized hardware exists, preserving exact artifact identities.
- [ ] Audit all prerequisites and evidence. Missing runtime/GPU, unresolved semantics or missing baseline keep the overarching goal active.

## Progress ledger

Ruling: The user has already requested direct execution without lengthy questions; keep existing stack and execute locally with independent sidecar audits. No new product design is introduced. Git-only worktree/commit automation is inapplicable because the workspace is not a repository.

Pre-flight: Task 1 produces conflicts bound to the current manifest, Task 2 produces the final bundle consumed by Tasks 3/4. Do not freeze final sampling/baseline before exclusions are settled. Sidecar runtime and CVE audits are read-only and do not modify those interfaces.

Progress 2026-10-13: Previous goal turn made concrete progress (new audited tools, full source profile and runtime/source evidence). User confirmed original CVE database/exporter are lost, and selected **Kaggle**, not Colab, for GPU preparation. Do not request lost files again or mark GPU readiness complete before a real Kaggle report and eventual bounded model-load/memory test.

Task 1 implementation: 7 initial RED→GREEN tests; independent reviewer found six important failures (JS literals, incomplete inventory, duplicate ZIP members, benchmark read/hash race, quadratic same-split payload reads, source-bearing published SQLite). All reproduced in RED and fixed; 16 focused tests GREEN. CLI requires all8datasets, helper reports whether full-project inventory was scanned. Actual corrected full audit is live under unified exec session **89164**, process **38996**, command `python -X utf8 -m training.audit_pretraining_overlap datasets/training-semantic-screened-20261012 docs/pre-finetuning-overlap-20261012`; last observed 150,000 records. Revalidate that exact handle/process before any restart. Source-bearing SQLite is temporary, not published. Interrupted earlier scratch docs/.overlap-6rxirb5o remains: attempted validated native cleanup was blocked by tool policy; do not bypass it. Original archives were not deleted or edited.

Task 3 snapshot: full580617-row profile completed, then independent review identified unapproved explicit status leakage, config/template hash race, binary tokenizer assets omission. All reproduced RED→GREEN; 14 focused tests pass. Rebuilt immutable corrected snapshot at docs/pre-finetuning-profile-20261013 (source manifest efb307c99ff25479959a1591481024ff1f54bdcd2d4bca38744e6c791f8bfe50). Missing semantic flag + source readinessTrue remains legacy flag eligibility only, not independent semantic approval. Proposal sqrt task weights is training-only, CVE0; final language weights/cards remain incomplete. Old profile20261012 is preserved historical, not latest.

Task 4 tools: agent implemented training/freeze_evaluation.py +47 tests (reportedRED38→GREEN47); no actual freeze yet, to avoid locking a pre-cleanup bundle as final. Readiness API pointer implementation reviewed locally and tested; fixed Python3.11 Path.is_junction compatibility via lstat/reparse flag (regression RED→GREEN). Fresh independent review of freezer/readiness is in progress: Parfit **01a1369b-e35a-7970-aaa4-9d82d03f4b48**. Collect findings and fix Important with TDD; do not re-review previously closed overlap/profile reviewers.

Kaggle deliverable: training/kaggle/preflight.py, build_preflight_notebook.py, Forge-Kaggle-preflight.ipynb; 4 tests RED→GREEN, actual cell executed locally in a temp directory without training/install/download. Report target kaggle-preflight-report.json; user must run on Kaggle and attach. Notebook reports per-device VRAM, does not combine two GPUs automatically, never training-approved. No Kaggle session or user account was accessed.

Latest full suite before freezer/new profile regressions/Kaggle additions: 384passed,4skipped (Windows symlink creation unavailable). A fresh full suite is required after the final review fixes; do not use that prior count as latest completion evidence. No fine-tuning, model inference, paid compute, deployment or external publication performed.

Fresh integration verification 2026-10-13: `python -m pytest backend/tests -q` completed exit0: **443passed,4skipped in46.38s**. Four skips are Windows symlink-permission tests. Generated Kaggle notebook separately validated by nbformat:1codecell, Internet not required. Freezer/readiness independent review still pending; full overlap process remains active, last delivered160000scanned. Overarching pre-fine-tuning goal is not complete.

Ruling: Reviewer-declined universal fuzzy recall, renames/embedded clones/fork ancestry and semantic approval remain actual open prerequisites, not silently cleared by MinHash. Power-loss durability and malicious filesystem races beyond demonstrated binding are unverified; stage/rename provides normal failed-run isolation, not certification. Cards omit source origin/inclusion reason and are snapshots only. Token profile checks cached bounds, not fresh recount or proof of origin; full unchanged-source equality is prior evidence. Keep these limits explicit.

## Verified continuation — 2026-10-13 (supersedes live-process notes above)

- Overlap audit session89164/process38996 is terminal exit0:580617records,685525views,3110pairs (1274exact_tokens,1836Jaccard), benchmarkpairs0 foronly3wholefiles. Do NOT restart that completed scan.
- Source currentparent: datasets/training-semantic-screened-20261012 SHAefb307c99ff25479959a1591481024ff1f54bdcd2d4bca38744e6c791f8bfe50.
- Task2 implementation: training/eligibility.py, repair_training_overlap.py, verify_overlap_repair.py; profile uses shared flag eligibility. Initial13repairtestsRED→GREEN; independent verifier3testsRED→GREEN. Review Bernoulli01a136c8-e0ba-7883-a1e0-4990f904d6ce found trusted-audit identity and repo_url/project omission. Added trusted lock (training/overlap-audit-20261012.lock.json), reproduced removal-of-edge/reportrewrite and bothaliascasesRED→GREEN;16repairtestsnowpass. Globalrepo producercheck+independentcheck usesall6fields.
- Actualderive session29886 finishedexit0 beforecode-reviewfixes: datasets/training-overlap-screened-20261013,459713retained,120904recoverablyexcluded, all58523Testunchanged,0knownpairsremain. Independentfullverifier session75550 thenfinishedexit0, checked EVERY retainedrow exactdict equality, allquarantinecanonicalJSONSHAagainstsource,8archiveCRC/SHA, globalrepoaliases0 and normalizedexactprojection0, trustedexternal auditlock matches. No rebuild necessary: this verifier independently supplies missing producerlock/globalalias acceptance evidence. Originalsourcesunchanged.
- NewmanifestSHA aa924c323632bdd3265b62263515618c3c60678f9829a69d46771f86ecca4392; activepointerupdatedwithitssemanticfileSHA ed20e3ad47ef5350967c633bdad0e54c2f312f4d7c05900b7fec366fd7cdf223. APIverified blocked/semantic_review_pending, NOTtrainingapproved.
- Counts Train356672/Validation44518/Test58523. CodeAnalysisTrain0;3545pendingheldoutrecords remain forsource review, notvalidatedsecuritygroundtruth. All11909priorCodeAnalysisTrainexcluded (10997semanticreason,912viahigher-splitgroups);17CodeAnalysisValidationexcludedvia groups. TestGeneration101165excludedvia connectedrepositorygroups, notclaim101165badtargets. No taskexceptheldCodeAnalysislostallTrain.
- Newfullprofile completedexit0: docs/pre-finetuning-profile-overlap-20261013,459713rows; weightsstillproposal, cardsstillincomplete. No needreprofileoldparentagain.
- Parfit01a1369b-e35a-7970-aaa4-9d82d03f4b48 returned5inspectionfindings; mainREPRODUCEDbeforefix: unrelatedsemanticapproval, manifestreadrace, transientZIPsubstitution/restoration, toolturn/toolcalls/functioncall, extra-message-fieldtargetleak. ALLfixedwithRED→GREEN. Validators nowaccept optionalmanifest_data snapshot; semanticsTrue additionallyrequiresmatchingmanifest_sha256; finalsourcehashrecheck. FreezerprivateverifiedZIPsnapshots, rejects toolconversation, projectsrole/contentonly. Existinglate-mutationtest updated to injectduring snapshotTestread instead of originalpathread.52freezertests and73readinesstests pass (4Windows symlinkskips).
- Frozenactual80Testcasesat benchmarks/frozen-overlap-20261013,10foreach8datasets,seed42,finalmanifestSHAabove,samplesSHA f6a0d81c5980438c0c1746d921e39982ec74b92d9fc79bcdb221b007e6d280eb. Freezecompletedexit0. baseline_executed=false, semantic_ground_truth=false; CVERowsnotapproved, no modelcalled. All3CodeReviewtasksrepresented. No final trainingrecipe or baseline score yet.
- Finalfreshfullbackendtest command python -m pytest backend/tests -q:470passed,4skipped,38.91s,exit0(session84295). Bothreviewersclosed; no outstanding subagents fromthiscontinuation. Existinginterrupted hidden audit scratchremains because deletiontoolpolicyblock; do not bypass.
- UpdatedmainchecklistandtrainingREADMEandnewdocs/overlap-repair-20261013.md. Outstanding: finaltask/languageweights, assistant-onlyformatter/tokenizerrecipe, fullcards/sourceorigin/inclusionreason, realmanifest-boundQwen/Phi runner/scoring+baseline; broaderfork/clone/benchmarkcoverage; actualKaggleGPUreportandmemorysmoke. Userrequestedalllocalprep, so do NOTclaimgoalcomplete ortrainingready.

Ruling: Preserve allTest evenunapproved; excludeallunapprovedTrain. This leavesCodeAnalysisheldoutpendinginartifactbutNOTvalidatedsecurityevaluation. Cost if misread: falselyreportedsecurityaccuracy; eligibilityandreportmustcontinueexplicitlyblockit.

Ruling: Accept alreadyproducedoverlapbundleonlyafterindependentfullverificationwithtrustedlockandallrepoaliases, insteadofrepeatingacorrectmultiminutebuild. Verificationprovedallactualrows; futurebuilderincludesfixes. Cost ifverificationfails: do notactivatebundle; hereallcheckspassed.

Final reviewer-declined scope: neitherreviewerjudgedactualdata orsemanticaccuracy;mainfullaccounting/CRC/SHA/eligibility/globalclosure verificationcoversactualdata, notsemantictruth. Literalheuristics/universalfuzzyrecall remainopen; cachedtokenboundsnotfreshrecountbecauseeveryretainedconversationunchanged. No deferredminorfindingswereissued.

## Formatter and sampling continuation — 2026-10-13

- New formatter and Train-only task/language sampler implemented with 20 initial RED tests, then GREEN. Added golang/raw-profile consistency test, reproduced RED, fixed alias; 21 focused tests pass. Synthetic prefix masking assertion strengthened to exact independently counted 48 characters.
- Sampling plan bound to current manifest aa924c323632bdd3265b62263515618c3c60678f9829a69d46771f86ecca4392 and profile SHA8f9a815002b138024779f8fb225356e0b083f250a607d4dad9ee04d43f99d5f6. Square-root task and conditional language balancing; natural within-bucket source distribution; replacement/seed42/356672 proposed draws. Prepared policy, not applied training or optimality claim.
- Offline scan session46508 terminal exit0:459713 rows inventoried, all eight archive hashes checked before/after, 399019 eligible Train/Validation shapes/special-marker inventories checked,356672 per-row Train weights validated and summed to expected task probabilities.70 actual tokenizer/formatter calls (69 unique; repeated Debugging shortest Validation example) passed with cached counts equal, max2048. No full new token recount or dataset-code execution.
- Dewey wrote source cards only; main inspected document and verified inventory against existing manifest/profile evidence. Cards and separate balance evidence linked from checklist/README.
- Independent reviewer Fermat reported no important findings in final code; additionally exercised eight Qwen masking/count/budget cases. Both subagents closed. No outstanding review tasks.
- Fresh backend suite session57033 terminal exit0:491passed,4skipped,53.82s. Focused suite session33128 terminal exit0:21passed. Report docs/training-format-and-balance-20261013.md and summary JSON. No live processes to wait for from this stage.
- Still open: actual trainer integration, GPU-compatible dependency/model pins and memory smoke, final hyperparameters, real manifest-bound Qwen/Phi runner/scoring/baseline, semantic approval and wider contamination review. Kaggle report not received. No model inference, fine-tuning, installs or downloads performed; training_approved remains false. Do not claim all pre-training work finished.
