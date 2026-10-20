# Debugging — source-context pilot

Prepared from the existing SWE-Gym data only, per user direction. No new corpus, dependency installation, training, upload, or model/checkpoint modification.

## Artifact

`datasets/debugging-context-pilot-20261016-v3/forge-debugging-context-pilot.zip`

- 50 Train, 10 Validation; original IDs and repository-separated splits preserved.
- ZIP contains train.jsonl, validation.jsonl, report.json.
- SHA256: `fabc2e4529552369ad8f46d4bdfb28342c7a38e2f0a0e910b7ff7a362e82d93b`.
- Maximum complete chat length: Train 1198, Validation 1671 tokens, pinned Qwen tokenizer. Limit 2048, no truncation.
- Old dataset ZIP SHA remains `337bd7ce05d2f5714f359974b2c2c99969767c2caae6be2263170c37b09e9724`.

## Corrections and limitations

The old cleaner called strip() on unified diffs. In eight investigated candidates the stripped patch failed git apply --check while the original parquet patch passed against the same base source. Future cleaning now preserves patch and test_patch whitespace. Existing datasets were not overwritten.

This pilot restores the exact original parquet assistant patch, after checking instance ID, repository, base commit and agreement with the previously stripped answer. All 60 selected patches differ from the old target in outer whitespace (not all differences are harmful). Source-patch hashes are recorded. Existing test_patch metadata is unchanged and was not executed.

Original files are retrieved from fixed-commit HTTPS URLs, revalidated against cached bytes, and hashed. Only original-code excerpts are embedded. Whole repeated issue text is removed only when exact text/indentation matches. Context uses changed-file paths and old hunk ranges from the reference patch, with eight surrounding lines: **oracle-assisted selection**, not a realistic retrieval benchmark. Shortest-first candidate selection biases difficulty. One candidate was excluded after an HTTPS connection reset; one Validation candidate exceeded the token limit. Both are documented in report.json.

## Verification

`python -m training.verify_debugging_context_pilot datasets/debugging-context-pilot-20261016-v3`

Verified all 60 raw targets, old-split membership, unique IDs, repository separation, source hashes/excerpts, exact token counts and assistant-only formatting, strict git apply --check, ZIP CRC and payloads, and original archive SHA. Details: artifact directory verification.json. No Test payload read, source code executed, functional tests, measured accuracy or training.

Focused regressions: **13 passed, 1 skipped** (Windows symlink privileges).
Full backend: **572 passed, 5 skipped, 2 failed**. Failures are earlier notebook relaunch/resume regression and baseline localhost transport-error classification; not repaired in this dataset task.

## Next gate

Run isolated functional checks and assess development examples before a fresh adapter experiment from the pinned base model. Do not resume the old checkpoint with this different dataset binding. No automatic training approval follows from patch applicability. This is a 50-example pilot, not a replacement preparation of all 756 Train examples.
