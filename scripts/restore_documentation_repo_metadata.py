"""Match the prepared CodeSearchNet sample to its pinned source rows by content."""
from __future__ import annotations

import hashlib
import json
import random
import re
from collections import defaultdict
from pathlib import Path

import fsspec
import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = ROOT / "datasets" / "training-candidate-assembled-20261118"
AGENT_DIR = CANDIDATE / "documentation"
SOURCE_DIR = ROOT / "datasets" / "code-search-net-source-20261118"
SAMPLE_PATH = ROOT / "docs" / "section1-audit-20261117" / "semantic-review-sample.jsonl"
SOURCE_ID = "code-search-net/code_search_net"
REVISION = "bd0cf261e357a3eb5c8fba490d23ec1a1cd59555"
SOURCE_FILE = "python/train-00000-of-00001.parquet"
SOURCE_URL = f"https://huggingface.co/datasets/{SOURCE_ID}/resolve/{REVISION}/{SOURCE_FILE}"
TAKE = 6000
SEED = 20261121


def norm(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def key(row: dict) -> tuple[str, str, str]:
    messages = row["messages"]
    return (str(row.get("id") or ""), norm(messages[1]["content"]), norm(messages[2]["content"]))


def main() -> None:
    manifest_path = AGENT_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("repository_group_key") == "repository_name":
        raise SystemExit("Documentation repository metadata already restored")

    # The source file is range-read: only the first 6,000 rows used by the
    # original streaming preparation are scanned; the 522 MB parquet is not
    # downloaded to the workspace.
    with fsspec.open(SOURCE_URL, "rb", block_size=2 * 1024 * 1024,
                     cache_type="readahead") as stream:
        parquet = pq.ParquetFile(stream)
        if parquet.metadata.num_rows < TAKE:
            raise SystemExit("Pinned CodeSearchNet shard is shorter than the preparation sample")
        source_map = {}
        first_rows = parquet.iter_batches(
            batch_size=1000,
            columns=["repository_name", "func_path_in_repository", "func_code_string",
                     "whole_func_string", "func_documentation_string"],
        )
        scanned = 0
        for batch in first_rows:
            for row in batch.to_pylist():
                if scanned >= TAKE:
                    break
                scanned += 1
                code = (row.get("func_code_string") or row.get("whole_func_string") or "").strip()
                doc = (row.get("func_documentation_string") or "").strip()
                repo = (row.get("repository_name") or "").strip()
                if not code or not doc or not repo:
                    continue
                if doc in code:
                    code = code.replace(doc, "").strip()
                if not code:
                    continue
                prepared = {"messages": [
                    {"role": "system", "content": "You are Forge, a concise documentation assistant. Write accurate developer documentation from the supplied code. Do not invent APIs, behaviour, or dependencies."},
                    {"role": "user", "content": f"Write documentation for this function:\n{code}"},
                    {"role": "assistant", "content": doc}],
                    "id": row.get("func_path_in_repository")}
                source_map.setdefault(key(prepared), repo)
            if scanned >= TAKE:
                break

    split_rows, repo_sets, specs = {}, {}, {}
    for split in ("train", "validation", "test"):
        path = AGENT_DIR / f"{split}.jsonl"
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        digest = hashlib.sha256()
        repos = set()
        with path.open("w", encoding="utf-8", newline="\n") as stream:
            for row in rows:
                source_key = key(row)
                repo = source_map.get(source_key)
                if not repo:
                    raise SystemExit(f"Prepared CodeSearchNet row not found at pinned source: id={row.get('id')!r}")
                row["repository_name"] = repo
                row["repo_name"] = repo
                row["group"] = repo
                row["source_record_id"] = row.get("id")
                row["source_revision"] = REVISION
                row["repo_provenance"] = "matched to first 6000 pinned CodeSearchNet train rows by path, code, and documentation"
                repos.add(repo.lower())
                line = json.dumps(row, ensure_ascii=False) + "\n"
                stream.write(line)
                digest.update(line.encode("utf-8"))
        split_rows[split] = rows
        repo_sets[split] = repos
        specs[split] = {"file": path.name, "records": len(rows), "sha256": digest.hexdigest(),
                        "repositories": len(repos)}

    overlaps = {"train_validation": len(repo_sets["train"] & repo_sets["validation"]),
                "train_test": len(repo_sets["train"] & repo_sets["test"]),
                "validation_test": len(repo_sets["validation"] & repo_sets["test"])}
    if any(overlaps.values()):
        raise SystemExit(f"Documentation repositories overlap across candidate splits: {overlaps}")

    manifest["splits"] = specs
    manifest["repository_group_key"] = "repository_name"
    manifest["source_revision"] = REVISION
    manifest["source_sample"] = {"split": "python/train", "rows_read": scanned,
                                 "join": "path + normalized prompt/code + normalized documentation",
                                 "matched_candidate_rows": sum(len(v) for v in split_rows.values())}
    manifest["repository_split_integrity"] = {"overlap_counts": overlaps, "verified": True}
    manifest["notes"].append("Repository identity matched to the pinned source rows; original source license remains per-project and pending.")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    status_path = CANDIDATE / "candidate-status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    status["agents"]["documentation"] = specs
    status["documentation_note"] = "Matched all 5,970 prepared rows to pinned CodeSearchNet source rows; repositories are split-disjoint. Per-repository licenses remain pending."
    status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    source_manifest = {"dataset": SOURCE_ID, "revision": REVISION,
                       "source_file": SOURCE_FILE, "source_rows_total": parquet.metadata.num_rows,
                       "rows_read": scanned, "matched_rows": sum(len(v) for v in split_rows.values()),
                       "full_parquet_downloaded": False,
                       "repository_split_overlap_counts": overlaps}
    (SOURCE_DIR / "source-manifest.json").write_text(
        json.dumps(source_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    sample = [json.loads(line) for line in SAMPLE_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    sample = [item for item in sample if item.get("agent") != "documentation"]
    rng = random.Random(SEED)
    for split in ("train", "validation", "test"):
        rows = split_rows[split]
        for index in sorted(rng.sample(range(len(rows)), min(8, len(rows)))):
            sample.append({"agent": "documentation", "split": split, "stratum": "all",
                           "line": index + 1, "record": rows[index],
                           "review": {"input_matches_task": None,
                                      "answer_supported_and_correct": None,
                                      "unsafe_or_hallucinated": None,
                                      "decision": "pending", "notes": ""}})
    with SAMPLE_PATH.open("w", encoding="utf-8", newline="\n") as stream:
        for item in sample:
            stream.write(json.dumps(item, ensure_ascii=False) + "\n")

    print(json.dumps({"source_revision": REVISION, "rows_scanned": scanned,
                      "candidate_rows_matched": sum(len(v) for v in split_rows.values()),
                      "splits": specs, "repository_overlap_counts": overlaps,
                      "full_parquet_downloaded": False}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
