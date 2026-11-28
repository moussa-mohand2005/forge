# PrimeVul GitLab license evidence — 2026-11-18

Scope was derived directly from the active Code Analysis Train and Validation JSONL, not the earlier pre-filter project inventory. There are 16 GitLab project URLs and 756 active candidate rows. The source rows use 31 distinct project/commit pairs.

## Evidence gathered

- Fetched each of the 31 exact source commits through Git and enumerated its committed tree.
- Every source commit contained at least one root or nested `LICENSE`, `LICENCE`, `COPYING`, or `COPYRIGHT` file; 60 such file entries were recorded with path, SHA-256 of decoded/re-encoded UTF-8 response text, opening text, and SPDX markers where present in `primevul-gitlab-commit-license-review.json`.
- The GitLab Projects API returned current project license metadata for 10 projects: 9 projects / 307 candidate rows returned a license key and URL, while 1 project / 16 rows did not. Six freedesktop.org API requests covering 433 rows returned an HTTP 200 bot-check HTML page, so their API metadata is unavailable; that is not evidence that those projects lack a license.
- The 16 projects and 756 rows are a subset of the corrected non-GitHub inventory (134 URLs / 11,849 rows after recovering source project URLs). The other 118 URLs / 11,093 rows are outside this GitLab-specific pass; Bitbucket is covered separately and Android source-license review remains pending.

## Limits

Finding a license or copyright file at the source commit establishes that the file existed at that commit. It does not establish that every sampled code file is covered by that top-level license: per-file headers, vendored code, subdirectory licenses, and exceptions still need review. No rows were cleared or excluded based on this pass; all remain pending human/source-time license review. The project API data is current metadata only and is kept separate from commit-time evidence.

The Projects API documents the `license` query option and project-level license fields ([GitLab Projects API](https://docs.gitlab.com/api/projects/)). The repository tree endpoint supports querying a specific ref and recursively listing the committed tree ([GitLab Repositories API](https://docs.gitlab.com/api/repositories/)).


