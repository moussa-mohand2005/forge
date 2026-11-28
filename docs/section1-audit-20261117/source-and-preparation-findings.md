# Source and preparation findings — 2026-11-17

These are audit findings, not permission to train. Original JSONL files are unchanged.

## Blocking: original benchmark test data reused for training

The configured source `Code-TREAT/PrimeVul_original` explicitly distributes the original PrimeVul test split (publisher card: https://huggingface.co/datasets/Code-TREAT/PrimeVul_original). Local manifest puts20,146 examples from this source into train. This does not establish leakage in every possible benchmark, but invalidates treating original PrimeVul test as unseen after training on this bundle. Preserve these files as evidence; exclude this source from a future approved training bundle until a legitimate training-source replacement is prepared. The current generated vulnerable answers are generic templates, not grounded localization or fixes.

## Provenance / grouping

The original preparation notebooks drop intermediate `group` values at finalization. Code Review initially used `row.get('repo')` or the first path component; this was later rebuilt from `repo_name`. Test Generation, Debugging, and Documentation project identities have since been recovered from source IDs, preserved prompts, or pinned source-row matches, and split isolation is now checked directly. DevOps has no source repository field and retains a derived prompt-prefix group. Existing manifest claims by themselves are not proof of split separation.

## Licensing observations (publisher cards inspected)

- SWE-Gym: card declares MIT: https://huggingface.co/datasets/SWE-Gym/SWE-Gym . This declaration does not by itself recover per-repository provenance lost in transformation.
- github-codereview: license metadata is `other`: https://huggingface.co/datasets/ronantakizawa/github-codereview . Do not auto-approve as permissive.
- PrimeVul mirror: metadata says MIT, body refers to original repository. More importantly, source is the original test set (above).
- TestGenEval mirror: no license declaration visible in inspected card: https://huggingface.co/datasets/kjain14/testgeneval . Original project and underlying code licenses still need review.
- CodeSearchNet explicitly says each repository has its own license and per-example licenses are not supplied: https://huggingface.co/datasets/code-search-net/code_search_net . At initial audit the local path IDs had not been mapped to `repository_name`; that mapping was later restored from the pinned source sample, while per-project license checks remain pending.
- NL2SH-ALFA declares MIT and distinguishes40,639 unverified train pairs from600 manually verified test pairs. Train/test are configurations, not conventional split arguments: https://huggingface.co/datasets/westenfelder/NL2SH-ALFA . Do not describe all prepared DevOps data as execution-verified.

No license_review flags were promoted; all remain pending until traceable review.

## Trainer discrepancy

`datasets/train-qlora.ipynb` reads caps from sampling-plan.json, concatenates capped pools once, and never uses mix_fraction. Its heading claims sqrt weighting. Its encoder masks a token-count prefix without asserting exact prefix token equality; regression testing of loss masking is still required. It reads messages without enforcing license/semantic approval. It must not be used for final training as-is.

## Audit limits

The initial structural/token/hash audit in `report.json` and `progress.json` is a historical snapshot of the pre-assembled datasets tree; both now identify themselves as superseded. For the current assembled candidate, use `datasets/training-candidate-assembled-20261118/candidate-status.json` and run `scripts/verify_section1_candidate.py`. Whitespace-normalized matches are candidate duplicate evidence, not proof of all clone/fork coverage. No semantic population approval has been issued and no training has been launched.

## Update — Code Review provenance rebuild (2026-11-18)

The earlier Code Review preparation used `row.get("repo")`; the pinned source schema exposes `repo_name`. It therefore fell back to the first path component, which did not substantiate repository separation. The isolated candidate was rebuilt from source revision `c3e3c6e7e9f61e3e7a5b52894bcd440d586ae6ca`, grouping on and retaining `repo_name`, plus a stable source-record hash. Exact normalized duplicates and over-2048-token rows were filtered before deterministic 80/10/10 repo grouping. All 732 repository groups are disjoint across the three outputs. Counts remain 186,931 / 23,367 / 23,366. A new Code Review semantic sample replaces the old sample rows.

The source card says repositories were selected for permissive licenses, but its current dataset metadata is `other`. Per-repository license checks remain pending; the rebuild does not change the license gate. Current split hashes and source parquet hashes are recorded in the source and candidate manifests.

The held-out test splits of `ronantakizawa/codereview-bench` were also pinned and scanned. All 115 repositories present in its code-editing or comment-generation test data were removed from every Code Review candidate split (5,554 Train, 3,478 Validation, 3,371 Test rows). A follow-up scan found zero exact normalized example matches and zero shared repositories in any remaining split. Other external benchmark and fuzzy-clone checks across the full six-agent candidate remain pending.

## Update — Debugging repository metadata (2026-11-18)

The transformed SWE-Gym user prompt preserved `Repository: owner/name`, although finalization dropped the separate group field. Recovered `repo_name` from that exact prompt prefix for all 1,431 original rows. All 1,431 prompts and patch targets exactly match the source Parquet at reconstructed data-bearing commit `26a6eae79ae9cb6d4307c3cc99c126fbf23cb3f0` (source file SHA-256 is in `swegym-source-history-and-match.json`). The original notebook did not pin a revision. The six Train, two Validation, and three Test repositories remain split-disjoint.

Commit-specific GitHub license lookup for the active Debugging candidate covered 1,145 `(repo, base_commit)` pairs from the source rows. Every pair returned a license file response: 477 Apache-2.0, 382 BSD-3-Clause, 117 MIT, and 169 `NOASSERTION`. The host dataset's MIT declaration does not settle licensing of embedded project files; the unknown declarations and per-file rights remain pending.

## Update — Test Generation repository metadata (2026-11-18)

All 1,672 TestGenEval candidate IDs match the `owner__repo-issue-pull` form. Recovered `repo_name`; the original 16/9/10 split groups were disjoint. Exact task-ID overlap with pinned SWE data was zero, but the candidate shared ten repositories with benchmark data. Quarantined those ten repositories (101 rows); active 12/6/6 groups now have no task-ID or repository overlap with the audited sets. The upstream history identifies `b1d85082bcedf9cc3bfde4191f912c20bd2ab428` as the only data-bearing revision, but the notebook used unpinned `main`; this reconstruction and its limitations are recorded in `testgeneval-source-history.json`. The source dataset has no visible license declaration, so licensing remains blocked.

## Update — Documentation repository metadata (2026-11-18)

Matched every one of the 5,970 prepared CodeSearchNet rows against the first 6,000 rows of the pinned Python Train shard (revision `bd0cf261e357a3eb5c8fba490d23ec1a1cd59555`) using function path, normalized prompt code, and documentation. Restored `repository_name`; the resulting 116 Train, 57 Validation, and 58 Test repository groups are disjoint. The parquet was read by HTTP ranges rather than fully downloaded. CodeSearchNet does not provide per-example licenses, so repository license review remains pending.

## Update — DevOps source match and verified-test audit (2026-11-18)

Matched every prepared command pair to the pinned `westenfelder/NL2SH-ALFA` Train CSV at revision `a99cb5784cf5c2a42b1cc26c1903d9c3b35206ba`. The verified source Test CSV contains 300 rows and 300 unique pairs; no candidate Train, Validation, or Test row matches it. The candidate's own Test was sampled from the source Train split, so it is not the publisher's verified test. The old grouping key is the first 20 characters of the natural-language prompt because the source has no repository field; groups are disjoint across the prepared splits. Source Train is described as unverified, and semantic/safety review remains pending.

## Update — PrimeVul official test exclusion (2026-11-18)

The official PrimeVul test CSV was audit-only. Candidate Train and Validation initially shared 68 and 82 projects with official test, respectively; no normalized exact function match was found. Removed all 219 official test projects from both candidate splits, dropping 9,371 Train and 17,089 Validation rows. Re-audit confirms zero shared projects and zero exact function matches. Final Code Analysis counts are in `candidate-status.json` and its manifest.

## Update — SWE task benchmark audit (2026-11-18)

Compared Debugging task IDs against pinned SWE-bench test (2,294 IDs), SWE-bench Verified test (500 IDs), and SWE-Gym-Lite (230 IDs). No exact instance ID intersects the two SWE-bench test sets. There were 202 exact overlaps with SWE-Gym-Lite (159 Train, 22 Validation, 21 Test); those task IDs were removed from all candidate splits. Re-audit confirms zero exact task-ID overlap. Candidate projects still overlap SWE-Gym-Lite projects, so no project-level isolation claim is made for that source.

## Update — Code Review quality triage (2026-11-18)

The upstream CodeReview-Bench card documents positive-example filters: `quality_score >= 0.5`, comment length at least 50 characters, and types bug/security/performance/refactor/suggestion. Applied those criteria to candidate positive rows and retained source negative examples only when the target is exactly `No issues found.` This retains 119,233 / 12,507 / 13,265 Train/Validation/Test rows; 76,256 excluded rows are preserved in `datasets/quarantine-20261118/code-review-quality-filter/`. Six repo groups had no rows after filtering. This is quality triage based on the source's published benchmark policy, not semantic approval; the review sample and training gate remain pending.

Exact prompt-duplicate analysis was refreshed after the filter: `candidate-exact-duplicate-audit.json` covers only the current active candidate. Repeated Code Review prompts may represent multiple distinct inline comments on the same diff; they require multi-reference interpretation and were not discarded as simple duplicates.

## Update — DevOps ambiguous multi-target prompts (2026-11-18)

The current DevOps Train split had 671 repeated exact natural-language prompts (2,306 rows) with distinct shell targets. The largest was `Display help` (327 different commands), followed by `Display version` (112). These requests do not identify a command, so all rows from those repeated prompt groups were moved to reversible quarantine rather than keeping an arbitrary target. The active DevOps Train split now has 30,120 rows. See `devops-ambiguous-prompts.json` and `datasets/quarantine-20261118/devops-ambiguous-duplicate-prompts/`.

An additional lexical scan flagged 1,764 active DevOps commands for review: recursive deletion, filesystem/device operations, elevated privilege, broad permissions, remote-script pipes, infrastructure deletion, or destructive database terms. Categories overlap and the scan is only a triage aid (for example, `wipefs --no-act` is a dry run). No command was executed and no row was removed from this scan. Reports: `devops-command-risk-scan.json` and `devops-command-risk-triage.json`.

## Update — Global cross-agent repository isolation (2026-11-18)

The union of 563 repositories in any identity-bearing agent Validation/Test split was checked against all identity-bearing Train splits. Removed 2,287 Train rows (2,080 Code Review and 207 Test Generation) into reversible quarantine. Post-exclusion re-scan found zero Train rows sharing a repository with any identity-bearing evaluation split. Held-out list and SHA are recorded in `cross-agent-heldout-repositories.txt` and `cross-agent-global-repository-exclusion.json`. DevOps cannot participate because its source has no repository identity; its split groups are derived from prompt prefixes.


## Update — semantic mismatch quarantine (2026-11-18)

Static spot-checks of the existing review sample found three Test Generation rows whose tests did not match the supplied code, two high-priority DevOps scope/argument-safety mismatches, and four additional DevOps outputs that were malformed shell alternatives or did not perform the requested action. All nine exact rows were verified by content hash and moved to reversible quarantine; candidate manifests, sampling weights, exact duplicate indexes, semantic sample, and quarantine reconciliation were refreshed. The remaining DevOps file-edit example is valid under GNU/Linux; BSD/macOS portability is unresolved because the task does not name an OS. See `devops-find-sed-portability-review.json`. The lexical risk scan missed the two high-priority cases. No command was executed, and training approval remains false.


A Debugging semantic spot-check found that the sampled Moto patch handled stopped EC2 instances but omitted the explicitly requested ELB health-check failure case. That exact row was verified by SHA-256 and moved to `datasets/quarantine-20261118/debugging-incomplete-healthcheck-patch/`; active Debugging Train is now 982 rows. This is an advisory partial-patch finding, not population-wide semantic approval.


A Code Analysis sample row from `suricata` was labeled CWE-347, although the sampled `DetectRunCleanup` function contains no cryptographic signature verification. The exact row was moved to reversible quarantine pending human adjudication; see `code-analysis-semantic-spotcheck.json`. CWE-347 concerns improper verification of cryptographic signatures ([MITRE CWE-347](https://cwe.mitre.org/data/definitions/347.html)). Active Code Analysis Train is 37,335 rows.


A Documentation sample review found one docstring/function contradiction: the prose claimed that console transformers are removed, while the code only prints a notice and explicitly says it does not remove them. The exact record was moved to `datasets/quarantine-20261118/documentation-description-mismatch/`; the candidate retains 5,969 active records across Documentation splits. See `documentation-semantic-spotcheck.json`.

## 2026-11-18 — PrimeVul GitLab current metadata triage
Queried all 16 GitLab-hosted project URLs in the PrimeVul non-GitHub inventory (756 rows): 9 projects / 307 rows returned a current license key and URL; 7 / 449 had no license metadata. The other 89 URLs / 11,189 rows remain untouched. This is current project-level metadata only, not commit-specific or per-file license clearance. Detailed evidence: primevul-gitlab-metadata-triage.md and primevul-gitlab-current-metadata.json. GitLab documents the public project endpoint and license fields at https://docs.gitlab.com/api/projects/.

## 2026-11-18 — corrected PrimeVul GitLab source-commit review
Recomputed the active scope directly from assembled Code Analysis Train/Validation JSONL: 16 GitLab URLs / 756 rows / 31 source commit pairs. Git-fetched each exact commit and found 60 root/nested license/copyright file entries, with at least one in every commit. Corrected the earlier API tally: 9 projects / 307 rows returned a current license key, 1 / 16 did not, and 6 freedesktop.org projects / 433 rows returned a bot-check HTML page; do not interpret the latter as no license. All still require file-level legal review. See primevul-gitlab-metadata-triage.md, primevul-gitlab-current-metadata-summary.json, and primevul-gitlab-commit-license-review.json.

## 2026-11-18 — PrimeVul Bitbucket commit audit
Reviewed 4 active Bitbucket Cloud projects / 376 rows / 4 exact source commit refs using Bitbucket's source API. Two source trees / 286 rows were fetched and contain root or nested license files; two projects / 90 rows were not accessible through the public API. No rows were cleared. Evidence: primevul-bitbucket-metadata-triage.md and primevul-bitbucket-commit-license-review.json.

## 2026-11-18 — PrimeVul provenance inventory correction
The earlier 105-entry non-GitHub inventory included a combined project_url=None row (3,545 examples) and omitted the now-resolved mjg59/linux GitHub source. Rejoined all 43,614 active candidate rows to the pinned source with zero identity or commit mismatches. Restored 3,449 Android rows to 30 canonical Google source repo URLs from their exact commit URLs; verified 96 mjg59_linux rows against the exact mjg59/linux GitHub commit. Current non-GitHub inventory is 134 URLs / 11,849 rows; 84 URLs / 7,268 rows remain outside GitLab, Bitbucket, and Android source checks. Reconciliation: primevul-source-provenance-reconciliation.json; exact commit evidence for the GitHub follow-up: primevul-mjg59-license-followup.json.

## 2026-11-18 — PrimeVul Android root-tree audit
Fetched Gitiles JSON root trees for all 144 exact Android repo/commit pairs across 30 repositories / 3,449 active rows. 130 roots had a license/NOTICE/copyright/module-license marker; 14 did not. Only 114 rows have a source file basename, and no full paths are provided. This is repository-root evidence, not per-example clearance. See `primevul-android-license-triage.md` and `primevul-android-gitiles-root-audit.json`.

## 2026-11-18 — PrimeVul PHP commit license follow-up
For 1,084 active rows / 41 source commits from git.php.net, 40 exact commit hashes were present in the php/php-src mirror and had the PHP License 3.01 at root (1,056 rows). One commit / 28 rows was unavailable in the mirror. Per-file coverage remains pending. See `primevul-php-license-triage.md` and `primevul-php-github-mirror-license-review.json`.


## PrimeVul held-out repository aliases

A URL-identity audit found the original official-test exclusion matched only the PrimeVul `group`/`project` name and missed repositories whose source URL used a hosting alias or fork name. Quarantined 2,478 Code Analysis Train rows across GnuTLS (1,262), php-src (1,084), ghostpdl (1), Android's libxml2 mirror (35), and mjg59/linux (96). The preserved `core` candidate was verified as Android system/core, distinct from LibreOffice core. Exact row list and rationale: `datasets/quarantine-20261118/code-analysis-primevul-test-project-alias-overlap/`; independent audit: `primevul-official-test-project-alias-audit.json`. Active Code Analysis is now 34,857 Train / 6,279 Validation.


A second provenance pass parsed repository names from PrimeVul `source_commit_url` values and identified 648 additional Train rows where the candidate project URL said MuPDF but the commit URLs identified held-out `ghostpdl` (646) or `mujs` (2). These were added to the existing alias quarantine. Active Code Analysis Train is 34,209 rows; alias quarantine totals 3,126 rows. The scope and commit-pair evidence are recorded in `primevul-official-test-project-alias-audit.json`.


A broader repository-slug scan found and quarantined 111 further held-out source rows: 57 gst-plugins-good and 54 barebox. The broad slug collision for Android system/core (131 rows) was checked and retained because the official test project core resolves to LibreOffice/core. Total alias quarantine: 3,238 rows; active Train: 34,097.


An exact-commit lookup resolved one Code Analysis record with a missing source commit URL: `ttinterp.c` at `c7c55972758a93350882c32147801a3485b010fe` is an official GhostPCL commit, despite its MuPDF project URL. It was added to alias quarantine.


Audited 15 legacy GNOME project URLs (684 active PrimeVul rows) against GNOME GitLab. All 26 exact repo-commit pairs were found; all 26 exact commit root trees contain legal marker files. GitLab metadata had no license key for any of the 15 projects. These results do not establish source-file rights; report `primevul-gnome-gitlab-commit-license-review.json`.


Audited D-Bus and ConnMan source refs: D-Bus/D-Bus GLib 343 active rows across 6 exact GitLab commit pairs, all with root legal markers; ConnMan 194 rows across 2 exact kernel.org commit refs, both with root COPYING. Per-file review remains pending; evidence in `primevul-dbus-connman-commit-license-review.json`.


Mapped the legacy chrony URL to GitLab `chrony/chrony`: 197 active rows across two exact commits; both exact refs contain a GPL-2.0 root `COPYING`. Individual source-file licensing remains pending. Evidence: `primevul-chrony-gitlab-commit-license-review.json`.


Mapped the legacy OpenSSH source to the official portable mirror: 186 active rows across three exact commits, all with root `LICENCE`. The candidate rows have no `source_file_path`, so per-file license matching remains pending. Evidence: `primevul-openssh-github-mirror-license-review.json`.


Audited seven Linux maintainer trees: 494 active PrimeVul rows across eight exact kernel.org commit refs; all had root `COPYING`. Distinct source identities and exact-ref files are recorded in `primevul-linux-kernel-branch-license-review.json`; sample-file license and branch lineage/benchmark overlap review remain pending.
