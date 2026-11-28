"""Compare the Code Review candidate against the held-out CodeReview-Bench test sets."""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq
from huggingface_hub import HfApi, hf_hub_download


ROOT = Path(__file__).resolve().parents[1]
BENCH_ID = "ronantakizawa/codereview-bench"
REVISION = "a3f489693c9a5adce3487956d2bbfb49db4f5db6"
SOURCE_DIR = ROOT / "datasets" / "codereview-bench-test-source-20261118"
CANDIDATE = ROOT / "datasets" / "training-candidate-assembled-20261118" / "code-review"


def norm(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def row_key(row: dict) -> tuple[str, str, str, str]:
    return (norm(row.get("repo_name")).lower(), norm(row.get("file_path")),
            norm(row.get("diff_context")), norm(row.get("reviewer_comment")))


def candidate_key(row: dict) -> tuple[str, str, str, str]:
    messages = row["messages"]
    user = messages[1]["content"]
    prefix = "\n\nChange to review:\n"
    path, diff = row.get("file_path") or "", user
    if user.startswith("File: ") and prefix in user:
        path, diff = user[len("File: "):].split(prefix, 1)
    elif user.startswith("Change to review:\n"):
        diff = user.split("\n", 1)[1]
    return (norm(row.get("repo_name")).lower(), norm(path), norm(diff), norm(messages[2]["content"]))


def main() -> None:
    prior_path = SOURCE_DIR / "overlap-report.json"
    prior = json.loads(prior_path.read_text(encoding="utf-8")) if prior_path.is_file() else {}
    SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    info = HfApi().dataset_info(BENCH_ID, revision=REVISION)
    if info.sha != REVISION:
        raise SystemExit(f"Unexpected benchmark revision: {info.sha}")
    test_files = sorted(s.rfilename for s in info.siblings
                        if s.rfilename.startswith("data/") and "/test/" in s.rfilename
                        and s.rfilename.endswith(".parquet"))
    if not test_files:
        raise SystemExit("No benchmark test parquet files found")

    files, benchmark_keys, benchmark_repos = {}, set(), set()
    benchmark_rows = 0
    for name in test_files:
        path = Path(hf_hub_download(repo_id=BENCH_ID, repo_type="dataset", filename=name,
                                    revision=REVISION, local_dir=SOURCE_DIR))
        files[name] = {"local_file": str(path.relative_to(ROOT)),
                       "bytes": path.stat().st_size, "sha256": sha256(path)}
        parquet = pq.ParquetFile(path)
        for batch in parquet.iter_batches(batch_size=1024):
            for row in batch.to_pylist():
                key = row_key(row)
                if key[0] and key[2] and key[3]:
                    benchmark_keys.add(key)
                    benchmark_repos.add(key[0])
                benchmark_rows += 1

    exact_counts, exact_keys, split_repos, rows_by_repo = {}, {}, {}, {}
    for split in ("train", "validation", "test"):
        path = CANDIDATE / f"{split}.jsonl"
        exact_keys[split] = set()
        split_repos[split] = set()
        rows_by_repo[split] = defaultdict(int)
        matches = 0
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            key = candidate_key(row)
            split_repos[split].add(key[0])
            rows_by_repo[split][key[0]] += 1
            if key in benchmark_keys:
                matches += 1
                exact_keys[split].add(key)
        exact_counts[split] = matches

    repo_overlap = {split: len(repos & benchmark_repos) for split, repos in split_repos.items()}
    rows_from_benchmark_test_repos = {
        split: sum(count for repo, count in rows_by_repo[split].items() if repo in benchmark_repos)
        for split in split_repos
    }
    report = {"benchmark": BENCH_ID, "revision": REVISION,
              "benchmark_test_rows_scanned": benchmark_rows,
              "benchmark_test_unique_review_keys": len(benchmark_keys),
              "benchmark_test_unique_repositories": len(benchmark_repos),
              "candidate_unique_repositories": {s: len(v) for s, v in split_repos.items()},
              "shared_repositories_with_benchmark_test": repo_overlap,
              "candidate_rows_from_benchmark_test_repositories": rows_from_benchmark_test_repos,
              "exact_content_matches_with_benchmark_test": exact_counts,
              "benchmark_files": files,
              "matching_policy": "normalized exact repo_name + file_path + diff_context + reviewer_comment",
              "interpretation": "Exact key matches identify reused examples; shared repo counts identify project-level overlap.",
              "audit_mutates_candidate": False,
              "exclusion_applied": prior.get("exclusion_applied", False),
              "exclusion_repository_list_sha256": prior.get("exclusion_repository_list_sha256")}
    out = SOURCE_DIR / "overlap-report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
