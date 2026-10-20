# Debugging Train audit — 2026-10-15

Scope: read-only structural census of 756 active Train records, manual static review of 20 Train examples, and provenance comparison to the locally available original SWE-Gym parquet. No dataset changes, model calls, training, upstream-code execution, or repository tests.

## Reproducible sample

Sort Train by `(token_count, record_id)`. Split into four consecutive equal-count quartiles (189 each). In each quartile select the five smallest ascending SHA256 values of UTF-8 `debug-audit-42\0` + record_id. Review the full prompt and patch. This is a stratified diagnostic sample, NOT a statistically validated estimate of semantic error rate; rare repositories are not guaranteed representation.

| # | Record ID prefix | Tokens | Repository | Static observation |
| --- | --- | ---: | --- | --- |
| 1 | 73341ae59d73 | 463 | MONAI | Flag-handling patch plausibly addresses traceback; depends on unprovided surrounding implementation/private backend API. |
| 2 | 0de250c2a2bb | 595 | mypy | Diagnostic-message change aligned with issue, source function absent from input. |
| 3 | 11ec408b976d | 814 | moto | Duplicate-schedule check and exception aligned with issue; implementation files absent. |
| 4 | 9edf5ed8a7cd | 784 | moto | Missing-schedule checks and message changes aligned; missing source context. |
| 5 | 001b903c47b2 | 531 | mypy | Match-subject visitor change plausibly addresses example; visitor implementation absent. |
| 6 | 5f063de452fe | 1151 | MONAI | Threads track_meta through converters; feature request gives no converter source. |
| 7 | 46f123aff6d4 | 1012 | moto | Cleanup over global instance collections plausibly relevant; lifecycle definitions absent. |
| 8 | 07380a90423c | 943 | dvc | Read-only-cache handling plausibly relevant; remote implementation absent. |
| 9 | 83702b5d3e37 | 1199 | moto | Guard for nonexistent list aligned; long test-name list, no validator implementation. |
| 10 | 697a9ff9df1e | 898 | dvc | Cache-status optimization aligned, includes incidental doc/style edits. |
| 11 | 4ec07a74d94a | 1507 | moto | CloudFormation endpoint support aligned; requires unprovided model interfaces. |
| 12 | e3bcea9b9235 | 1313 | dvc | Implements --all rather than literal suggested --workspace; plausible alternative, not automatically mislabeled. |
| 13 | b57ce5438dd8 | 1559 | mypy | Contextmanager plugin change aligned; entire issue repeated twice. |
| 14 | 0d43fc1b2ecc | 1387 | dvc | Remote selection fix plausibly aligned; issue contains useful partial original function, still no structured checkout context. |
| 15 | 6e619c636d4c | 1329 | MONAI | List/Tensor decollation implementation aligned; added doc examples have missing parentheses, not proof implementation fails. |
| 16 | 745fba2dd7ea | 1830 | mypy | Typing-extension alias changes aligned; broad semantic-analyzer context absent. |
| 17 | e5985a48a070 | 1925 | MONAI | Spacing copy change plausibly related, plus unrelated-looking rocauc typing edit; duplicated issue and image-dependent report. Needs source/test validation, not blanket rejection. |
| 18 | 3a90340318eb | 1717 | pydantic | Warning config/forward-reference handling aligned; `raise UserWarning` behavior needs verification against requested warning semantics. No execution-based verdict. |
| 19 | 94340e3598c9 | 1794 | mypy | PartialType guard aligned with traceback; long trace but no original checker implementation. |
| 20 | ab7d2391ae6b | 1906 | MONAI | Tuple-to-parameter mapping aligned with error; entire issue repeated twice. |

## Census and provenance findings

1. **756/756 user messages exactly follow the cleaner's format:** repository + base commit + problem statement + JSON lists of fail-to-pass/pass-to-pass test identifiers. There is no separately retrieved/embedded original repository-code section. Some issues themselves contain snippets or traces; do NOT describe all prompts as containing zero code. `training/clean_debugging_dataset.py` confirms the construction. Original source only appearing in the assistant diff is not input context.
2. **756/756 patches exactly match the original parquet `patch.strip()`**, and **756/756 problem statements match the original `problem_statement.strip()`**, by instance_id with repository/base_commit equality. This rules out altered targets in this preparation path, NOT incorrect upstream labels or insufficient source context.
3. **33/756 whole problem statements consist of the same whitespace-normalized word sequence repeated twice.** Three selected cases (13,17,20) have this issue. This repetition already exists in the matched upstream problem statements. No automatic deletion or normalization was performed.
4. Train contains eight repositories: MONAI 182, mypy 177, dvc 159, moto 154, pandas 44, pydantic 18, hydra 12, bokeh 10. **Validation is 31 dask cases; Test is 11 Modin cases.** Repository separation is intentional and must not be removed to inflate performance, but Validation Loss on dask is not direct evidence of Modin repair ability. No Train samples come from Modin; unseen-repository evaluation is legitimate but harder and narrowly sampled.
5. Static review finds many plausible problem/patch pairs, not evidence that the whole dataset is corrupt. No claim that 20 patches pass or fail repository tests, no semantic approval, and no accuracy estimate.

## Decision

Do not spend another epoch on the unchanged issue-only-to-patch preparation. The demonstrated input-contract gap is concrete; its share of the observed model failures is not causally established. Preserve existing splits, dataset and epoch-one adapter as experimental history.

Next bounded change: create a separate source-grounded pilot from Train with pinned original-code context, separately prepared Validation examples, exact provenance and no reference-answer leakage. Remove duplicated issue text only in that new version, inspect incidental patch changes rather than silently rewriting gold labels, and drop over-budget examples rather than truncate source/answer. Recount with the pinned tokenizer; adequate code context may reduce retained examples under the current 2048-token policy. Source selection using gold changed-file paths must be explicitly labelled oracle-assisted and is not production retrieval performance. Real code retrieval must not secretly inspect gold solutions.

Before retraining, establish a source-grounded, isolated applicability/test evaluation on development cases. Final inspected Modin Test cases must not become the feedback set for selecting training epochs. A new pilot experiment should start from the pinned base model with a fresh adapter/configuration, rather than silently continuing an incompatible dataset/checkpoint binding. Existing adapter remains available for comparison. Training the pilot, fetching repository contexts, fixing dataset preparation and running source tests are proposed next work, not completed by this audit.
