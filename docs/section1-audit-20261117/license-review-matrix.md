# Source license review — candidate datasets (2026-11-18)

This is a provenance triage, not legal advice or approval to train. Dataset-host metadata and upstream project declarations do not establish rights in every embedded code example.

| Agent | Source | Public declaration inspected | Current decision | Blocking detail |
|---|---|---|---|---|
| Debugging | SWE-Gym/SWE-Gym | Hugging Face card says MIT | Repository provenance recovered; license review pending | All 1,431 original prepared prompts/patches match data commit `26a6eae79ae9cb6d4307c3cc99c126fbf23cb3f0`; loader was unpinned. Commit-specific checks cover 1,145 active repo/base-commit pairs: 477 Apache-2.0, 382 BSD-3-Clause, 117 MIT, 169 `NOASSERTION`, with a license endpoint response at every ref. Review individual file rights and 169 unknown declarations before approval. |
| Code Review | ronantakizawa/github-codereview | Hugging Face metadata `other`; card describes permissively licensed source repos | Repository provenance restored; license review pending | Refreshed from pinned revision `c3e3c6e7e9f61e3e7a5b52894bcd440d586ae6ca`; excluded CodeReview-Bench test repos, filtered positive quality/type/length, and quarantined five repositories held out in other agents. Active data has 606 repository groups. See active current GitHub inventory for per-repository counts; source-time/per-file license matching remains. |
| Code Analysis | DLVulDet/PrimeVul | Upstream GitHub repository exposes MIT LICENSE; mirror metadata also MIT | Repository code license is documented, examples still pending | Historical pre-alias audit (43,615 Train/Validation rows) covered 860 repo/commit pairs: 772 had a license file at that ref, 421 were `NOASSERTION`, and 88 had no license at the ref or the ref was unavailable. The follow-up recovered 96 `mjg59/linux` rows and verified the exact commit and `COPYING` file; classifier output is `NOASSERTION`. Detected licenses include GPL/LGPL. The current inventory has 134 non-GitHub project URLs (11,849 rows); Android source trees were checked at 144 commits / 3,449 rows, PHP mirror evidence covers 40 commits / 1,056 rows, and 96 rows were attributed to `mjg59/linux`. All still need source-time review; see `primevul-non-github-projects.csv` and `primevul-commit-license-inventory.json`. |
| Test Generation | kjain14/testgeneval | No license declaration visible in inspected card | Repository provenance recovered; license review still blocked | After quarantining SWE benchmark and cross-agent held-out repositories, active splits have 12/6/6 repository groups. See `github-repository-license-inventory-current.json` for current declarations. Exact task-ID and repository overlap with scanned SWE benchmark sets is zero (see `test-generation-swe-repository-overlap.json`). HF history identifies the only data-bearing commit, but preparation used unpinned `main`; see `testgeneval-source-history.json`. Source-time licensing remains unverified. |
| Documentation | code-search-net/code_search_net | Hugging Face metadata `other`; card says each example has its own GitHub repository license and per-example license is not included | Repository provenance restored; license review pending | All 5,970 prepared records matched to pinned source rows and `repository_name` restored; 231 repositories are split-disjoint. Current GitHub inventory: 221 license files detected, 2 `NOASSERTION`, 10 no license endpoint/unavailable. Source-time and per-file license matching remains. |
| DevOps | westenfelder/NL2SH-ALFA | Pinned revision declares MIT | Source rows matched; training examples remain unverified | All prepared pairs match pinned `train.csv`; the separate 300-row verified `test.csv` has zero overlap. Source Train is described as unverified; keep license and command-quality reviews pending. |

Sources inspected: [SWE-Gym](https://huggingface.co/datasets/SWE-Gym/SWE-Gym), [github-codereview](https://huggingface.co/datasets/ronantakizawa/github-codereview), [PrimeVul upstream](https://github.com/DLVulDet/PrimeVul), [TestGenEval](https://huggingface.co/datasets/kjain14/testgeneval), [CodeSearchNet](https://huggingface.co/datasets/code-search-net/code_search_net), [NL2SH-ALFA](https://huggingface.co/datasets/westenfelder/NL2SH-ALFA).

No manifest `license_review` value was promoted. Candidate remains blocked from training.

Automated inventory: `github-repository-license-inventory-current.json` covers 1,284 active GitHub identities after the `mjg59/linux` alias rows were quarantined, against 1,294 identities in the initial query before quality/quarantine filtering; grouped counts are in `github-repository-license-summary.json`. `swegym-commit-license-inventory.json` checks Debugging repositories at each source base commit; `primevul-commit-license-inventory.json` checks PrimeVul at each example commit. GitHub's API is a triage aid only; it does not establish rights in every embedded file. DevOps has no repository identity, and 129 active PrimeVul project URLs / 8,764 rows are outside GitHub, listed in `primevul-non-github-projects.csv`.



### PrimeVul active-count update (2026-11-18)

The counts in the original Code Analysis row above describe the pre-alias-review inventory. A URL-based official-test audit quarantined 2,478 rows from five held-out repositories, including the 96-row `mjg59/linux` follow-up; the PHP, GnuTLS, ghostpdl, and Android libxml2 audit evidence also pertains to quarantined rows. Active Code Analysis now has 34,097 Train / 6,279 Validation rows. Its non-GitHub inventory has 129 URLs / 8,764 rows. Active GitHub commit inventory is 859 repo/commit pairs, with 771 license-file responses, 420 `NOASSERTION`, and 88 unavailable/no-license-at-ref results. The detailed initial result files remain historical; see `primevul-source-provenance-reconciliation.json` and `primevul-official-test-project-alias-audit.json`.


A subsequent `source_commit_url` check quarantined another 648 held-out ghostpdl/mujs rows carried under a MuPDF project URL. The active Code Analysis counts and non-GitHub inventory above reflect the updated candidate; source-mirror evidence is recorded separately and is not clearance.


The full source repository slug audit added 111 held-out GStreamer/barebox rows to quarantine; generic Android system/core was verified as a separate repository from the held-out LibreOffice core.


One additional row without source_commit_url was resolved by exact commit SHA to GhostPCL and quarantined; the active counts reflect it.


The legacy Ghostscript project URL currently aggregates 95 MuPDF rows and 93 jbig2dec rows; both components have exact-commit root `COPYING` evidence in `primevul-ghostscript-multi-repo-url-reconciliation.json`. File-level license review remains pending.


### Legacy GNOME sources

Mapped 15 legacy `git.gnome.org` projects / 684 active rows to GNOME GitLab. All 26 candidate repo-commit pairs matched exact SHAs, and every exact commit tree contained at least one root legal marker. The GitLab project API returned no license key for these 15 projects. This is repository-level evidence; per-code-file notices remain pending. Details: `primevul-gnome-gitlab-commit-license-review.json`. The remaining non-GitHub inventory outside the four exact-source review groups and the partial Artifex mirror pass is 36 URLs / 901 rows.


### D-Bus and ConnMan source checks

D-Bus/D-Bus GLib: 343 active rows across 6 repo-commit pairs; all exact commits resolve in GitLab and have root legal marker files. ConnMan: 194 rows across 2 exact commits on canonical kernel.org; root `COPYING` was fetched at both commits. These remain repository-level checks; per-file license review remains pending. See `primevul-dbus-connman-commit-license-review.json`. The remaining non-GitHub scope outside reviewed commit-level groups is 36 URLs / 901 rows.


### chrony

The legacy chrony source maps to GitLab `chrony/chrony`; 197 active rows across two commit IDs both match exactly and have a GPL-2.0 `COPYING` file at the exact ref. This is repository-level evidence only; per-file notices remain pending. See `primevul-chrony-gitlab-commit-license-review.json`.


### OpenSSH

Mapped the legacy Mindrot source URL to the official `openssh/openssh-portable` mirror. All 3 commit IDs (186 active rows) match, and root `LICENCE` exists at each exact ref. Source file paths are missing for these records, preventing per-example license matching; see `primevul-openssh-github-mirror-license-review.json`.


### Linux maintainer trees

Checked 7 kernel.org maintainer repositories covering 494 active rows / 8 commit refs. Every source commit page matched its SHA and each exact tree had root `COPYING`. These are repository-level GPL evidence; source-file coverage and ancestry/benchmark overlap with other Linux projects remain pending. See `primevul-linux-kernel-branch-license-review.json`.

Claws Mail: 158 rows across five exact commits; each commit has root GPL-3 `COPYING`. GNU cpio: 99 rows across the exact candidate commit, verified in a GitHub mirror that identifies itself as Savannah’s mirror; root GPL-3 `COPYING` is present. Savannah itself returned HTTP 502 during this pass. LinuxTV media_tree: 102 rows across three commits remain unresolved because the source commit pages could not be fetched. These checks are repository-level only; per-file review remains pending. Evidence: `primevul-claws-mediatree-cpio-commit-review.json`.

ELOG (Bitbucket): exact candidate commit `993bed4923c88593cc6b1186e0d1b9564994a25a` verified for 269 rows. No root license marker was found; the only discovered license file was for vendored CKEditor. Several nested tree requests hit HTTP 429, and candidate rows lack file paths. License coverage remains unresolved. Evidence: `primevul-elog-bitbucket-commit-review.json`.

Freedesktop cgit migration batch: 12 URLs / 321 rows. All 23 commit refs across 12 repositories matched exact SHAs in the corresponding freedesktop GitLab project APIs, and each matching tree had root `COPYING` or legal marker files (321 rows), including migrated Exempi and drm-misc repositories. Exact file paths are absent, so per-file licensing remains pending for every row. Evidence: `primevul-freedesktop-cgit-gitlab-commit-review.json`.

The GitLab project API matched cgit.freedesktop.org history for Exempi (migrated to `libopenraw/exempi`) and drm-misc (available under `drm/misc/kernel`), including the exact candidate refs. All 23 commits in this batch have root legal markers at those refs. Exempi’s upstream project page describes its 2.x licensing as BSD-style; source-file attribution still needs review. Per-file licensing remains pending.

NetworkManager provides a stronger per-file provenance check for 134 rows: both exact commits resolve; the basenames resolve uniquely to `libnm-util/nm-setting-vpn.c` and `src/core/nm-core-utils.c`; 132 prompt bodies match the exact-ref file and the remaining two match lines removed/changed in the exact fix-commit diffs. The file notices are LGPL-2+ and SPDX GPL-2.0-or-later respectively. This is file-level evidence; broad license and semantic review remain pending. See `primevul-networkmanager-file-provenance-review.json`.

GNOME Bluetooth: all 54 active examples resolve to the unique exact-ref file `lib/bluetooth-client.c`; function bodies match at commit `6b5086d42ea64d46277f3c93b43984f331d12f89`. Root legal markers and the file header are recorded at that ref. Per-file legal/semantic sign-off remains pending. Evidence: `primevul-gnome-bluetooth-file-review.json`.

NetworkManager VPNC: all 34 active rows resolve from their candidate `commit_id` to exact commit `07ac18a32b4e361a27ef48ac757d36cbb46e8e12`; all function bodies match the unique exact-ref file `src/nm-vpnc-service.c`. Root legal markers are recorded. The source rows lack `source_commit_url`; semantic and legal sign-off remain pending. See `primevul-networkmanager-vpnc-file-review.json`.

SPICE usbredir: 63 active rows map to exact commit `03c519ff5831ba75120e00ebebbf1d5a1f7220ab`; its missing `source_commit_url` was reconstructed from `commit_id`. The basename resolves uniquely to `usbredirparser.c`; function-body checks and root legal markers are recorded. Per-file/legal and semantic approval remain pending. See `primevul-usbredir-file-review.json`.

SPICE common: all 57 rows are tied to five exact commits and all five exact trees contain root `COPYING`. Fifty-six function bodies match the exact-ref file; the remaining test function matches the exact parent-side content before a commit-added test block. Fifty-four rows lack `source_commit_url`, so those refs were reconstructed from `commit_id`. Legal/semantic approval remains pending. See `primevul-spice-common-file-review.json`.

Avahi: all 86 active rows resolve to the unique file `avahi-core/server.c` across three exact commits in the current upstream repository. Eighty-three function bodies match the exact fix-commit files; three match the parent-side source before the associated fix. Each exact tree contains the LGPL-2.1 root `LICENSE`. Per-file legal/semantic review remains pending. Evidence: `primevul-avahi-file-review.json`.

cryptsetup: 89 active examples resolve to the unique exact-ref file `lib/luks2_json_metadata.c`; all function bodies match at commit `52f5cb8cedf22fb3e14c744814ec8af7614146c7`. Root `COPYING` and `COPYING.LGPL` evidence is recorded. File-level legal/semantic approval remains pending. See `primevul-cryptsetup-file-review.json`.

SSSD: 98 active examples resolve to four exact source files across four commits in `SSSD/sssd`. Ninety-four bodies match the fix-commit file, and four match the exact parent files before the associated fixes. Root `COPYING` is GPL-3 at all four refs. Per-file legal and semantic review remain pending. Evidence: `primevul-sssd-file-review.json`.

libX11: 115 active examples span eight exact commits. One hundred ten rows carry file basenames; five lack paths but were linked to unique changed files by function symbol and similarity. Overall, 103 function bodies match the exact ref, seven match parent preimages, and five need manual source-version review. Root `COPYING` exists at all eight refs. Per-file legal/semantic review remains pending. Evidence: `primevul-libx11-file-review.json`.
