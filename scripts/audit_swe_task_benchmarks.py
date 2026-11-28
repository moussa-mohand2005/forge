"""Audit Debugging tasks against SWE-bench and SWE-Gym benchmark task IDs."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pyarrow.parquet as pq
from huggingface_hub import HfApi, hf_hub_download


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "datasets" / "swe-task-benchmark-audit-20261118"
CANDIDATE = ROOT / "datasets" / "training-candidate-assembled-20261118" / "debugging"
BENCHMARKS = {
    "SWE-bench-test": ("princeton-nlp/SWE-bench", "test", "e48e2bd1e9fecd5bbd641e9414ac59da9f2e69f6"),
    "SWE-bench-Verified": ("princeton-nlp/SWE-bench_Verified", "test", "c104f840cc67f8b6eec6f759ebc8b2693d585d4a"),
    "SWE-Gym-Lite": ("SWE-Gym/SWE-Gym-Lite", "train", "f70b1a29ab120eb0a0ee7a1deb029825e735b2b0"),
}


def hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    prior_path = OUT / "audit-report.json"
    prior = json.loads(prior_path.read_text(encoding="utf-8")) if prior_path.is_file() else {}
    OUT.mkdir(parents=True, exist_ok=True)
    api = HfApi()
    candidate_rows = {}
    for split in ("train", "validation", "test"):
        candidate_rows[split] = [json.loads(line) for line in (CANDIDATE / f"{split}.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    all_ids = {str(row.get("id")) for rows in candidate_rows.values() for row in rows if row.get("id")}
    all_repos = {str(row.get("repo_name") or "").lower() for rows in candidate_rows.values() for row in rows}

    results, heldout_ids = {}, set()
    for label, (repo_id, split, revision) in BENCHMARKS.items():
        info = api.dataset_info(repo_id, revision=revision)
        if info.sha != revision:
            raise SystemExit(f"Unexpected revision for {repo_id}: {info.sha}")
        files = sorted(s.rfilename for s in info.siblings
                       if s.rfilename.endswith(".parquet") and (f"/{split}/" in s.rfilename or s.rfilename.startswith(f"data/{split}-")))
        if not files:
            raise SystemExit(f"No {split} parquet file in {repo_id}@{revision}")
        ids, repos, file_meta, rows_count = set(), set(), {}, 0
        for name in files:
            path = Path(hf_hub_download(repo_id=repo_id, repo_type="dataset", filename=name,
                                        revision=revision, local_dir=OUT / label))
            file_meta[name] = {"bytes": path.stat().st_size,
                               "sha256": hash_file(path),
                               "local_file": str(path.relative_to(ROOT))}
            parquet = pq.ParquetFile(path)
            columns = [col for col in ("instance_id", "repo", "repo_name") if col in parquet.schema.names]
            for batch in parquet.iter_batches(columns=columns, batch_size=2048):
                data = batch.to_pydict()
                rows_count += len(data.get("instance_id", []))
                ids.update(str(v) for v in data.get("instance_id", []) if v)
                repo_column = "repo" if "repo" in data else "repo_name"
                repos.update(str(v).lower() for v in data.get(repo_column, []) if v)
        intersection = ids & all_ids
        heldout_ids.update(ids)
        per_split = {}
        for candidate_split, rows in candidate_rows.items():
            matched = sum(str(row.get("id")) in ids for row in rows)
            candidate_repos = {str(row.get("repo_name") or "").lower() for row in rows}
            per_split[candidate_split] = {"rows": len(rows), "exact_instance_id_matches": matched,
                                          "shared_repositories": len(candidate_repos & repos)}
        results[label] = {"dataset": repo_id, "revision": revision, "split": split,
                          "rows_scanned": rows_count, "unique_instance_ids": len(ids),
                          "unique_repositories": len(repos),
                          "candidate_intersection_ids": len(intersection),
                          "candidate_matches_by_split": per_split,
                          "files": file_meta}

    heldout_path = OUT / "heldout-instance-ids.txt"
    heldout_data = "".join(f"{value}\n" for value in sorted(heldout_ids)).encode("utf-8")
    heldout_path.write_bytes(heldout_data)
    candidate_sets = {split: {str(row.get("id")) for row in rows if row.get("id")}
                      for split, rows in candidate_rows.items()}
    repo_sets = {split: {str(row.get("repo_name") or "").lower() for row in rows}
                 for split, rows in candidate_rows.items()}
    overall = {"sources": results,
               "heldout_instance_ids": len(heldout_ids),
               "heldout_ids_sha256": hashlib.sha256(heldout_data).hexdigest(),
               "candidate_exact_id_matches_by_split": {s: len(v & heldout_ids) for s, v in candidate_sets.items()},
               "candidate_repo_overlap": {},
               "audit_mutates_candidate": False,
               "exclusion_applied": prior.get("exclusion_applied", False),
               "excluded_task_rows_by_split": prior.get("excluded_task_rows_by_split"),
               "remaining_exact_id_matches_by_split": {s: len(v & heldout_ids) for s, v in candidate_sets.items()}}
    for label, result in results.items():
        for split in repo_sets:
            # Repo overlap is already counted per benchmark source in each result.
            overall["candidate_repo_overlap"].setdefault(split, {})[label] = result["candidate_matches_by_split"][split]["shared_repositories"]
    report_path = OUT / "audit-report.json"
    report_path.write_text(json.dumps(overall, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(overall, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
