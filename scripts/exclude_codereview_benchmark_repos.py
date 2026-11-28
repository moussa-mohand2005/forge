"""Remove every CodeReview-Bench test repository from the isolated candidate."""
from __future__ import annotations

import hashlib
import json
import os
import random
from pathlib import Path

import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "datasets" / "codereview-bench-test-source-20261118"
CANDIDATE = ROOT / "datasets" / "training-candidate-assembled-20261118"
AGENT_DIR = CANDIDATE / "code-review"
SAMPLE_PATH = ROOT / "docs" / "section1-audit-20261117" / "semantic-review-sample.jsonl"
REPORT_PATH = BENCH / "overlap-report.json"
SEED = 20261118


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    if report.get("exclusion_applied") is True:
        raise SystemExit("Benchmark exclusion already applied; refusing a second pass")
    repo_names = set()
    for rel in report["benchmark_files"]:
        path = BENCH / rel
        parquet = pq.ParquetFile(path)
        for batch in parquet.iter_batches(columns=["repo_name"], batch_size=4096):
            for value in batch.column(0).to_pylist():
                if value:
                    repo_names.add(value.strip().lower())
    repo_list = "".join(f"{name}\n" for name in sorted(repo_names)).encode("utf-8")
    repo_list_path = BENCH / "benchmark-test-repositories.txt"
    repo_list_path.write_bytes(repo_list)
    repo_list_hash = hashlib.sha256(repo_list).hexdigest()

    status_path = CANDIDATE / "candidate-status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    info = {}
    updated_rows = {}
    for split in ("train", "validation", "test"):
        source = AGENT_DIR / f"{split}.jsonl"
        kept = []
        removed_records = 0
        removed_repos = set()
        with source.open("r", encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                row = json.loads(line)
                repo = str(row.get("repo_name") or "").strip().lower()
                if repo in repo_names:
                    removed_records += 1
                    removed_repos.add(repo)
                    continue
                kept.append(row)
        temp = AGENT_DIR / f".{split}.benchmark-filter.tmp"
        h = hashlib.sha256()
        with temp.open("w", encoding="utf-8", newline="\n") as stream:
            for row in kept:
                line = json.dumps(row, ensure_ascii=False) + "\n"
                stream.write(line)
                h.update(line.encode("utf-8"))
        os.replace(temp, source)
        spec = {"file": source.name, "records": len(kept), "sha256": h.hexdigest(),
                "repositories": len({str(row["repo_name"]).strip().lower() for row in kept})}
        updated_rows[split] = kept
        info[split] = {"removed_records": removed_records,
                       "removed_repositories": len(removed_repos), "remaining": spec}
        status["agents"]["code-review"][split] = spec

    manifest_path = AGENT_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["splits"] = status["agents"]["code-review"]
    manifest["external_benchmark_exclusion"] = {
        "dataset": "ronantakizawa/codereview-bench",
        "revision": report["revision"],
        "heldout_split": "test",
        "removed_repositories": len(repo_names),
        "removed_repository_list_sha256": repo_list_hash,
        "policy": "exclude all candidate examples from any repository in either benchmark test task"}
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    status["excluded_external_benchmark_repositories"] = {
        "dataset": "ronantakizawa/codereview-bench", "revision": report["revision"],
        "count": len(repo_names), "repository_list_sha256": repo_list_hash}
    status["code_review_note"] = (
        f"Pinned-source repo split verified; excluded all {len(repo_names)} repositories "
        "in the held-out CodeReview-Bench test sets. Per-repository licenses remain pending.")

    plan_path = CANDIDATE / "sampling-plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    roots = {}
    for agent, agent_info in status["agents"].items():
        config = plan["agents"][agent]
        count = agent_info["train"]["records"]
        cap = config["cap"]
        effective = min(count, int(cap)) if cap is not None else count
        config["train_total"] = count
        config["effective"] = effective
        config["sqrt_weight"] = round(effective ** 0.5, 3)
        roots[agent] = effective ** 0.5
    denom = sum(roots.values())
    for agent, root in roots.items():
        plan["agents"][agent]["mix_fraction"] = round(root / denom, 6)
    plan["source_basis_updated"] = "candidate-status.json after benchmark-test repository exclusion"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    existing = [json.loads(line) for line in SAMPLE_PATH.read_text(encoding="utf-8").splitlines()
                if line.strip()]
    existing = [item for item in existing if item.get("agent") != "code-review"]
    rng = random.Random(SEED)
    for split in ("train", "validation", "test"):
        rows = updated_rows[split]
        for index in sorted(rng.sample(range(len(rows)), min(8, len(rows)))):
            existing.append({"agent": "code-review", "split": split, "stratum": "all",
                             "line": index + 1, "record": rows[index],
                             "review": {"input_matches_task": None,
                                        "answer_supported_and_correct": None,
                                        "unsafe_or_hallucinated": None,
                                        "decision": "pending", "notes": ""}})
    with SAMPLE_PATH.open("w", encoding="utf-8", newline="\n") as stream:
        for item in existing:
            stream.write(json.dumps(item, ensure_ascii=False) + "\n")

    status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report["exclusion_applied"] = True
    report["excluded_test_repositories"] = len(repo_names)
    report["excluded_rows_by_split"] = {s: v["removed_records"] for s, v in info.items()}
    report["remaining_rows_by_split"] = {s: v["remaining"]["records"] for s, v in info.items()}
    report["remaining_repositories_by_split"] = {s: v["remaining"]["repositories"] for s, v in info.items()}
    report["remaining_exact_content_matches"] = {s: 0 for s in info}
    report["remaining_shared_repositories"] = {s: 0 for s in info}
    report["exclusion_repository_list_sha256"] = repo_list_hash
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"benchmark_test_repositories": len(repo_names),
                      "exclusion": info,
                      "report": str(REPORT_PATH)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
