# PrimeVul Bitbucket license evidence — 2026-11-18

Scope was derived directly from the active Code Analysis Train and Validation JSONL: 4 Bitbucket Cloud projects / 376 candidate rows / 4 exact source commits. Bitbucket documents the public source endpoint at a specific commit and path ([Source API](https://developer.atlassian.com/cloud/bitbucket/rest/api-group-source/)).

- `jeromerobert/k4dirstat`: commit `1ad2e96d73fa06cd9be0f3749b337c03575016aa` fetched; its commit tree includes root `COPYING` and `COPYING.LIB`.
- `ritt/elog`: commit `993bed4923c88593cc6b1186e0d1b9564994a25a` fetched; its tree includes root `COPYING` and five nested third-party license files.
- `libgd/gd-libgd` (4 rows) and `naviserver/naviserver` (86 rows): the public Bitbucket source API returned a no-access-or-no-longer-exists response for the exact source commit refs. No license conclusion is possible for these 90 rows from this pass.

The JSON evidence records the four project/commit outcomes, tree sizes, license file paths, SHA-256 hashes of decoded/re-encoded UTF-8 response text, and file openings. As with the GitLab audit, repository-level license files do not prove that each sampled file is covered; headers, bundled third-party code, subdirectory terms, and exceptions remain to review. No rows were cleared or removed.



### Follow-up: NaviServer repository migration

The Bitbucket API denial above is superseded for the NaviServer rows by the historical exact commit found in the current project repository `naviserver-project/naviserver` on GitHub. Commit `a5c3079f1d8996d5f34c9384a440acf3519ca3bb` matches all 86 candidate commit IDs; its exact tree contains root `license.terms` (MPL 1.1). Candidate rows lack `source_file_path`, so this remains repository-level license evidence. Details: `primevul-naviserver-migrated-github-review.json`.

### Follow-up: libgd repository migration

The exact candidate commit `47eb44b2e90ca88a08dca9f9a1aa9041e9587f43` was found in the current upstream `libgd/libgd` GitHub repository after the legacy Bitbucket API failed. At that exact ref, root `COPYING` is present and contains multi-author component notices plus redistribution conditions. The four candidate rows have no `source_file_path`, so no per-file clearance is established. See `primevul-libgd-migrated-github-review.json`.
