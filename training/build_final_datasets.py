"""Build deduplicated, leakage-safe upload archives from processed datasets."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

try:
    from .final_dataset_audit import audit_sources, write_json
except ImportError:
    from final_dataset_audit import audit_sources, write_json


ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "datasets" / "agents"

SOURCES = {
    "code-analysis": [AGENTS / "code-analysis" / "processed" / "cvefixes-15554-clean.jsonl"],
    "code-review-code-refinement": [AGENTS / "code-review" / "processed" / "code_refinement-clean.zip"],
    "code-review-comment-generation": [AGENTS / "code-review" / "processed" / "comment_generation-clean.zip"],
    "code-review-diff-quality": [AGENTS / "code-review" / "processed" / "diff_quality-clean.zip"],
    "debugging": [AGENTS / "debugging" / "processed" / "swe-gym-debugging-clean.zip"],
    "devops": [AGENTS / "devops" / "processed" / "nl2bash-clean.zip"],
    "documentation": [AGENTS / "documentation" / "processed" / "javascript-documentation-clean.zip"],
    "test-generation": [AGENTS / "test-generation" / "processed" / "methods2test-clean.zip"],
}


def iter_rows(path: Path):
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            names = [n for n in archive.namelist() if n.endswith(".jsonl")]
            names.sort(key=lambda n: (0 if "train" in Path(n).stem else 1 if "validation" in Path(n).stem else 2, n))
            for name in names:
                with archive.open(name) as stream:
                    for line in stream:
                        if line.strip():
                            yield json.loads(line)
    else:
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    yield json.loads(line)


def user_hash(row: dict) -> str:
    existing = row.get("input_hash")
    if isinstance(existing, str) and existing:
        return existing
    messages = row.get("messages") if isinstance(row.get("messages"), list) else []
    user = next((m.get("content") for m in messages if isinstance(m, dict) and m.get("role") == "user"), "")
    return hashlib.sha256(str(user).encode("utf-8")).hexdigest()


def group_key(row: dict) -> str:
    repo = repository_key(row)
    if repo:
        return repo
    return "input:" + user_hash(row)


def repository_key(row: dict) -> str | None:
    meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    for container in (meta, row):
        for key in ("repository", "repo", "repo_url", "repository_url", "project", "proj"):
            value = container.get(key) if isinstance(container, dict) else None
            if isinstance(value, str) and value.strip():
                return "repo:" + value.strip()
    return None


class DisjointGroups:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, value: str) -> str:
        self.parent.setdefault(value, value)
        while self.parent[value] != value:
            self.parent[value] = self.parent[self.parent[value]]
            value = self.parent[value]
        return value

    def union(self, left: str, right: str) -> None:
        left_root, right_root = self.find(left), self.find(right)
        if left_root != right_root:
            self.parent[right_root] = left_root


def build_group_index(sources: list[Path]) -> DisjointGroups:
    groups = DisjointGroups()
    for source in sources:
        for row in iter_rows(source):
            repo = repository_key(row)
            input_group = "input:" + user_hash(row)
            if repo:
                groups.union(repo, input_group)
            else:
                groups.find(input_group)
    return groups


def split_for_group(value: str) -> str:
    bucket = int(hashlib.sha256(value.encode("utf-8")).hexdigest()[:8], 16) % 100
    return "train" if bucket < 80 else "validation" if bucket < 90 else "test"


def pair_key(row: dict) -> str:
    messages = row.get("messages") if isinstance(row.get("messages"), list) else []
    target = next((m.get("content") for m in messages if isinstance(m, dict) and m.get("role") == "assistant"), "")
    return hashlib.sha256((user_hash(row) + "\0" + str(target)).encode("utf-8")).hexdigest()


def build_one(name: str, sources: list[Path], output_dir: Path, official_split_dedup: bool = False) -> dict:
    archive_path = output_dir / f"{name}-final.zip"
    counts = Counter()
    seen_ids: set[str] = set()
    seen_pairs: set[str] = set()
    groups = None if official_split_dedup else build_group_index(sources)
    fd, temporary_name = tempfile.mkstemp(prefix=f"{name}-", suffix=".zip", dir=output_dir)
    os.close(fd)
    temporary = Path(temporary_name)
    staging = Path(tempfile.mkdtemp(prefix=f"{name}-staging-", dir=output_dir))
    try:
        writers = {split: (staging / f"{split}.jsonl").open("w", encoding="utf-8") for split in ("train", "validation", "test")}
        try:
            for source in sources:
                for row in iter_rows(source):
                    record_id = row.get("record_id")
                    pair = pair_key(row)
                    input_group = user_hash(row)
                    if isinstance(record_id, str) and record_id in seen_ids:
                        counts["duplicate_record_id_dropped"] += 1
                        continue
                    if pair in seen_pairs or (official_split_dedup and input_group in seen_ids):
                        counts["duplicate_exact_dropped"] += 1
                        continue
                    if isinstance(record_id, str):
                        seen_ids.add(record_id)
                    if official_split_dedup:
                        seen_ids.add(input_group)
                    seen_pairs.add(pair)
                    if official_split_dedup and row.get("split") in {"train", "validation", "test"}:
                        split = row["split"]
                    else:
                        split = split_for_group(groups.find(group_key(row)))
                    row["split"] = split
                    writers[split].write(json.dumps(row, ensure_ascii=False) + "\n")
                    counts[split] += 1
        finally:
            for writer in writers.values():
                writer.close()
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for split in ("train", "validation", "test"):
                archive.write(staging / f"{split}.jsonl", arcname=f"{split}.jsonl")
        os.replace(temporary, archive_path)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        if temporary.exists():
            temporary.unlink()
    return {"archive": str(archive_path), "counts": dict(counts), "records": sum(counts[s] for s in ("train", "validation", "test"))}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT / "datasets" / "final-clean")
    args = parser.parse_args()
    if args.output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing directory: {args.output_dir}")
    args.output_dir.mkdir(parents=True)
    built = {}
    for name, sources in SOURCES.items():
        built[name] = build_one(name, sources, args.output_dir)
        print(name, built[name])
    audits = {}
    for name in SOURCES:
        archive = Path(built[name]["archive"])
        audits[name] = audit_sources(name, [archive], license_evidence=False)
    manifest = {
        "version": 1,
        "status": "candidate_pending_license_review",
        "policy": "Each archive is deduplicated and split by repository when available, otherwise by input group. Upload only these archives to Kaggle.",
        "datasets": audits,
        "build_stats": built,
    }
    write_json(args.output_dir / "manifest.json", manifest)
    print(json.dumps({"output_dir": str(args.output_dir), "status": manifest["status"]}, indent=2))


if __name__ == "__main__":
    main()
