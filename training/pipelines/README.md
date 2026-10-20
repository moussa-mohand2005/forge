# Dataset preparation pipelines

Implemented offline preparation code; production data has not been cleaned by this
new pipeline. Existing pilot exports remain separate. Run from the project root.

## Contracts

| Source | Agent/task | Native input |
|---|---|---|
| CodeSearchNet Python/JavaScript | Documentation | Train Parquet |
| CodeReviewer Comment Generation | Code Review/comment | ZIP JSONL |
| CodeReviewer Code Refinement | Code Review/revised diff excerpt | ZIP JSONL |
| CodeReviewer Quality | Code Review/source binary label | ZIP JSONL |
| SWE-Gym | Debugging/unified patch from partial pre-fix excerpts | Parquet |
| Methods2Test | Test Generation/Java JUnit | Repository `dataset/*.tar.bz2` |
| CVEfixes | Code Analysis/recorded vulnerability explanation | Prepared SQLite DB |
| NL2Bash | DevOps/Bash command | Aligned `data/bash/all.nl`, `all.cm` |

TestGenEval and BugsJS are reserved for evaluation and rejected as training source
IDs. BugSwarm metadata alone is not a training pair; its future CI-log/fix adapter
requires actual downloaded and validated examples. Repository clones do not imply
the full benchmark is downloaded.

## Before a production run

1. Install requirements in a dedicated environment. The verified local Qwen tokenizer is
   `training/tokenizers/Qwen2.5-Coder-7B-Instruct`; it includes the chat template and
   tokenizer files only, not model weights or a GGUF model. The CLI never downloads a model.
2. Copy `config.example.json`, select the source(s), set project_root and tokenizer_path.
   2048 is a configurable total rendered-chat token budget, including the answer.
3. Review `source-provenance-catalog.json`, then provide reviewed license approvals. The empty example deliberately authorizes
   zero records. Each key defaults to `source:record_id` (row index if no native ID).
   Approval values require `approved_for_training: true`, `repo`, `spdx`, `scope`,
   `evidence_file`, and the evidence file's `sha256`. Check file-specific restrictions;
   repository licenses are not automatically sufficient. Quarantine records give IDs.
4. For missing repository metadata (notably Comment Generation), supply a verified
   `provenance_map` JSON per source. Entries keyed by record ID contain `repo` and
   optionally `license_approval` pointing to a reviewed source/file scope. Do not infer
   ownership from copyright text or invent missing metadata.
5. Map known fork URLs to a canonical project using `repository_groups`. Combine
   related sources in the same run to apply cross-source duplicate/holdout checks.

```powershell
python -m unittest training.pipelines.test_pipelines -v
python -m training.pipelines.run --config training/pipelines/config.example.json --output training/prepared-run-001
python -m training.pipelines.verify training/prepared-run-001
```

The second command is a template: fill in tokenizer and license prerequisites first.
For the existing local test environment, replace `python` with
`.\.venv-pipelines\Scripts\python.exe` (parser dependencies installed there).
No large processing has been started. Default limit is **10,000 records read per
source**, not accepted records; the report explicitly marks partial scans. Increase
only after inspecting a pilot and memory usage. Candidate rows and MinHash indexes
are held in memory; this first implementation is for bounded preparation runs.

## CVEfixes

Add `{"source":"cvefixes","path":"path/to/CVEfixes.db"}` after preparing the
SQLite database in Colab using the dataset's documented process. The downloaded
ZIP contains a compressed SQL dump, not a SQLite file. This pipeline will not execute
that SQL or inflate it on this disk. It joins file_change → fixes → cve read-only.
The reader uses `method_change` rows with `before_change='True'`, so the input is
method-level pre-fix code rather than the entire file. The recorded description is the target, never part of the input. No clean negatives,
line-level findings, inferred CWE or severity labels are fabricated. File-to-CVE
association needs manual review; this is not a complete general bug-detection corpus.
The adapter normalizes the English description, excludes obvious test-file paths,
and removes only a leading copyright/license comment block from the code. It keeps
repository, commit, CVE, file, and language in metadata. Records sharing a CVE are
not removed unless they are true duplicates; different changed files can be valid
separate examples.

## Guarantees and limits

- Raw files are read-only; ZIP/tar members are streamed without filesystem extraction.
- Python docstrings and JavaScript comments are removed before documentation tasks.
  JavaScript uses a parser, preserving comment-like text inside strings.
- Suspicious content and long examples are rejected, with no silent target truncation.
  Sensitive-data and Bash screening are heuristics, not proof of safety.
- Exact input duplicates are removed; conflicting targets are excluded. Approximate
  near-duplicate matches are grouped together (not deleted) to preserve valid variants.
- Connected repository/fork/duplicate groups inherit the most restrictive upstream
  split: test before validation before train. Upstream train groups use deterministic
  80/10/10 hash buckets. Row proportions need not be 80/10/10. NL2Bash uses request groups
  because per-example project provenance is unavailable; template leakage needs review.
- Each agent receives nonempty train/validation/test JSONL files as available, plus
  a shared report and rejection identifiers. Empty splits are not fabricated.
- Output must be a new directory. A crash during writing may leave an incomplete
  directory; treat absence of report.json as incomplete and use a fresh output path.
- No Docker, downloaded scripts, Bash commands, model training, or generated tests run.
- Java/JUnit pairs do not fill the project's remaining JS/TS/Vitest training gap.
