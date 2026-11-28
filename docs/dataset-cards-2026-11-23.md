# Dataset cards — the six Forge agents (23/11/2026)

Data lives in `datasets/<agent>/{train,validation,test}.jsonl` (local, not in Git) with a
`manifest.json` (counts, SHA-256, seed 20261107). The same files are on Kaggle as the private
dataset `datasetsss` (upload archive `datasets/forge-datasets-v3.zip`, SHA-256 in
`docs/section3-training-20261123/artifacts.json`). Every record is one chat
`system / user / assistant`; records over 2,048 Qwen2.5-Coder tokens were dropped, never truncated;
exact duplicates removed after whitespace normalisation; Unicode line separators normalised to `\n`.
Training additionally drops records over 1,024 tokens (T4 memory) and caps each agent at 6,000.

## Licences (read 23/11/2026 from the Hugging Face pages and linked repos)

| Agent | Source | Declared licence | Notes for publication |
|---|---|---|---|
| debugging | [SWE-Gym/SWE-Gym](https://huggingface.co/datasets/SWE-Gym/SWE-Gym) | MIT | Patches and issues come from 11 public Python repos with their own licences. |
| code-review | [ronantakizawa/github-codereview](https://huggingface.co/datasets/ronantakizawa/github-codereview) | `other` (terms not stated on the card) | Human review comments from public GitHub projects; treat as research use until terms are clarified. |
| code-analysis | [colin/PrimeVul](https://huggingface.co/datasets/colin/PrimeVul), mirror of [DLVulDet/PrimeVul](https://github.com/DLVulDet/PrimeVul) | MIT | Functions come from open-source C/C++ projects; CVE text from NVD. |
| test-generation | [kjain14/testgeneval](https://huggingface.co/datasets/kjain14/testgeneval) ([facebookresearch/testgeneval](https://github.com/facebookresearch/testgeneval)) | none on HF; repo code is **CC-BY-NC** | Non-commercial at most; fine for this academic project, must be stated in the report. |
| documentation | [code-search-net/code_search_net](https://huggingface.co/datasets/code-search-net/code_search_net) (python) | `other` | Functions keep the licences of their source repositories. |
| devops | [westenfelder/NL2SH-ALFA](https://huggingface.co/datasets/westenfelder/NL2SH-ALFA) | MIT | Built from nl2bash, LinuxCommands, NL2CMD, InterCode-Bash, tldr-pages (their licences not restated). |

Per the project policy, licence review is documentation for publication, not a precondition for training.

## Cards

### debugging
- **Source / version:** SWE-Gym; HF data commit reconstructed as `26a6eae7…` (manifest, `docs/section1-audit-20261117/`).
- **Contract:** system = diagnose and propose the smallest safe fix; user = repository + issue text; assistant = `Fix (unified diff):` + the upstream patch.
- **Counts:** 1,142 / 155 / 134 (train/validation/test); 437 train records ≤ 1,024 tokens were trained on.
- **Split:** by repository (no repo spans two splits).
- **Known limits:** no repository code in the prompt, so the model must guess file paths (21/50 tuned answers touch the reference file); long patches are filtered out by the 1,024-token training limit (62 % dropped).

### code-review
- **Source / version:** github-codereview (HF, revision not pinned in the manifest).
- **Contract:** system = review for bugs, regressions, security, missing tests; user = file path + diff hunk; assistant = one human review comment, or `No issues found.` (22 % of train).
- **Counts:** 186,931 / 23,367 / 23,366; 6,000 trained (cap).
- **Split:** by repository or file path.
- **Known limits:** human comments are short and often subjective (questions, nitpicks), so word-overlap metrics are low even for good reviews; no execution check possible.

### code-analysis (rebuilt 22/11/2026)
- **Source / version:** official PrimeVul files, revision `4fd71583…`; builder `datasets/code-analysis/build_from_primevul.py`.
- **Contract:** user = one C/C++ function; assistant = three lines `Summary / - Finding / Next step`, naming the CWE, the first sentence of the NVD description (versions removed) and the fix direction (upstream commit subject, or a CWE-specific generic fix for ~40 %).
- **Counts:** 4,936 / 572 / 874; train 36 % vulnerable (each vulnerable function + its fixed version + a length-matched safe function); test = official PrimeVul test split, 1:1.
- **Split:** PrimeVul's own splits; every project of the official test split removed from train/validation.
- **Known limits:** function-level input only; the fine-tuned model still misses almost all vulnerabilities (recall 1/21), so Forge does not use the adapter for this agent. The first build (2.1 % vulnerable, "unknown CWE") is kept in `datasets/quarantine-20261122/`.

### test-generation
- **Source / version:** TestGenEval; HF data commit reconstructed as `b1d85082…`.
- **Contract:** user = a Python source file; assistant = the project's real test file for it.
- **Counts:** 1,338 / 167 / 167; 360 trained (73 % longer than 1,024 tokens).
- **Split:** by repository where available.
- **Known limits:** TestGenEval is itself a benchmark, so it cannot also serve as an external benchmark; reference tests need the project installed to run, so generated tests were checked statically only (41/50 valid Python).

### documentation
- **Source / version:** CodeSearchNet, python subset.
- **Contract:** user = a function with its docstring removed (to avoid leaking the answer); assistant = the original docstring.
- **Counts:** 4,776 / 597 / 597; 4,701 trained.
- **Split:** by repository name.
- **Known limits:** the reference is whatever the original author wrote (sometimes one line, sometimes Sphinx params), so overlap metrics under-rate correct but differently-worded docs.

### devops
- **Source / version:** NL2SH-ALFA.
- **Contract:** user = a natural-language request; assistant = one bash command in a ```` ```bash ```` block.
- **Counts:** 32,427 / 4,053 / 4,053; 6,000 trained.
- **Split:** near-random (no repository grouping exists).
- **Known limits:** built from NL2SH-ALFA's training portion, whose pairs are unverified (the 600 verified pairs are ALFA's separate test set, not used here); commands were never executed, only checked with `bash -n`.

## Near-duplicate audit (24/11/2026)

`scripts/near_dup_audit.py` → `docs/section1-near-dup-audit-20261124.json`: MinHash (128 permutations)
over word 5-gram shingles of the user prompt, LSH 32×4, estimated Jaccard ≥ 0.8, every
validation/test record checked against **all six** agents' train splits.

| Agent | Validation near-dups | Test near-dups |
|---|---|---|
| debugging | 0 / 155 | 0 / 134 |
| code-review | 12 / 23,367 (+1 matching another agent's train) | 11 / 23,366 (0.05 %) |
| code-analysis | 37 / 572 (6.5 %) | 11 / 874 (1.3 %) |
| test-generation | 0 / 167 | 0 / 167 |
| documentation | 0 / 597 | 0 / 597 |
| devops | 7 / 4,053 | 9 / 4,053 (0.2 %) |

None of the near-duplicates is among the 50 seeded test items per agent used for the baseline and
fine-tuned evaluations (checked by id, or by file position for code-review and devops whose rows have
no id). code-analysis is the only notable case: the same functions recur across PrimeVul projects
(forks and vendored code) even though no official-test project is in train; its validation loss is
therefore slightly optimistic. Records were not removed (the trained V3 used these files); a future
data round should drop them. External benchmarks were not screened beyond the known fact that
PrimeVul and TestGenEval are themselves benchmarks, so neither is used as an external benchmark.
