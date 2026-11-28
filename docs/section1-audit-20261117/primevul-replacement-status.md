# PrimeVul replacement candidate update — 2026-11-18

Downloaded official-repository mirror `colin/PrimeVul` pinned to revision `4fd7158322872d711e90f091dbd8673ef32cb1be`; upstream DLVulDet/PrimeVul repository declares MIT. Train and validation artifact byte counts and SHA-256 are recorded in `datasets/primevul-official-source-20261117/source-manifest.json`. The official test file is retained for audit only and is not used for training.

Converted with the pinned local Qwen tokenizer. Each assistant response states the source binary triage label and warns against treating it as proof or inventing a cause/fix. Source project, commit ID, CWE and original target are retained. The first conversion measured placeholder text; exact final-message re-tokenization caught 91 train and 11 validation rows over 2048. These were excluded in strict2. Audit also found 161 projects shared between official train and validation. Strict3 excludes all 124,371 remaining train rows from shared projects, leaving 46,707 Train rows from 466 projects and 23,368 Validation rows from 216 projects.

The pinned official test file has 24,788 rows across 219 projects. Before exclusion, 68 projects (9,371 rows) overlapped candidate Train and 82 projects (17,089 rows) overlapped candidate Validation; no function matched exactly after whitespace normalization. All 219 official test projects were then excluded from both candidate splits. Final candidate: 37,336 Train rows from 398 projects and 6,279 Validation rows from 134 projects. Follow-up project and exact-function checks report zero overlap with official test. Test file SHA-256 is recorded in the source manifest.

This is a structurally prepared replacement candidate, not approved training data. `training_ready=false`; underlying repository licenses for code examples have not been individually established, label semantics need semantic review, and fuzzy/external benchmark checks beyond the official PrimeVul test remain to be done. It must not be mixed with the former PrimeVul-original-test bundle or used to claim a clean benchmark. Preserved prior attempts and sources for reproducibility; active-bundle pointer unchanged.


## URL alias follow-up (2026-11-18)

A repository-identity recheck found 2,478 Train rows from five official test repositories hidden behind differing group names or repository aliases. They have been removed from active Train and preserved at `datasets/quarantine-20261118/code-analysis-primevul-test-project-alias-overlap/` (SHA-256 recorded in its manifest). Active Code Analysis now has 34,857 Train rows / 394 projects and 6,279 Validation rows / 134 projects. A separate URL and commit audit reports zero reviewed alias rows remaining; the `core` slug collision with LibreOffice was reviewed and retained as a distinct Android repository. See `primevul-official-test-project-alias-audit.json`. Historical counts above describe the initial exclusion pass. Training approval remains false.


## Source commit URL identity follow-up (2026-11-18)

A scan of active `source_commit_url` values found 648 more Train rows under the MuPDF project URL whose actual commit repository was `ghostpdl` (646) or `mujs` (2), both official held-out projects. These rows are added to the existing reversible alias quarantine. Current alias quarantine total: 3,126 rows. Active Code Analysis: 34,209 Train / 6,279 Validation. Independent post-scan found no reviewed held-out aliases remaining in either split. See `primevul-official-test-project-alias-audit.json`, `primevul-ghostpdl-alias-commit-review.json`, and `primevul-mupdf-github-mirror-license-review.json`.


## Full source repository slug audit (2026-11-18)

Parsing all candidate `source_commit_url` values against official test project IDs identified another 111 Train rows: 57 gst-plugins-good rows under the GStreamer monorepo URL alias, and 54 barebox rows under the Pengutronix URL. The GStreamer commit URL matched the official test repository mirror; the test barebox repository is a fork of the official barebox mirror. Both were quarantined. The generic `core` hit (131 Android system/core rows) remains after review because the held-out `core` is LibreOffice/core, a separate repository. Total reversible official-test alias quarantine is now 3,238 rows. Active candidate: 34,097 Train / 6,279 Validation across 393 Train projects.


## Missing source URL commit forensics (2026-11-18)

One additional row (`id=14616`, file `ttinterp.c`) had `source_commit_url=None` despite a MuPDF `project_url`. Its exact SHA was located in the official ArtifexSoftware/ghostpdl repository, where the commit changes `base/ttinterp.c`; it was quarantined under the official-test project policy. Alias quarantine is now 3,238 rows. Active Code Analysis: 34,097 Train / 6,279 Validation.
