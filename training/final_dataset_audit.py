"""Streaming structural audit for the processed agent datasets."""

from __future__ import annotations

import hashlib
import json
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable, Iterator


SPLITS = ("train", "validation", "test")
REQUIRED_ROLES = ("system", "user", "assistant")


def _iter_source(path: Path) -> Iterator[tuple[str, dict]]:
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            for name in sorted(n for n in archive.namelist() if n.endswith(".jsonl")):
                inferred = next((split for split in SPLITS if split in Path(name).stem.lower()), "single")
                with archive.open(name) as raw:
                    for line_number, line in enumerate(raw, 1):
                        if not line.strip():
                            continue
                        try:
                            row = json.loads(line)
                        except json.JSONDecodeError:
                            yield inferred, {"__invalid_json__": line_number, "__member__": name}
                            continue
                        yield inferred, row
        return
    inferred = next((split for split in SPLITS if split in path.stem.lower()), "single")
    with path.open("r", encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                yield inferred, {"__invalid_json__": line_number, "__member__": str(path)}
                continue
            yield inferred, row


def _metadata(row: dict) -> dict:
    value = row.get("metadata")
    return value if isinstance(value, dict) else {}


def _first_string(row: dict, keys: Iterable[str]) -> str | None:
    meta = _metadata(row)
    for key in keys:
        for container in (row, meta):
            value = container.get(key) if isinstance(container, dict) else None
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def _repository(row: dict) -> str | None:
    return _first_string(row, ("repository", "repo", "repo_url", "repository_url", "project", "proj"))


def _input_hash(row: dict) -> str | None:
    for key in ("input_hash", "content_hash"):
        value = row.get(key)
        if isinstance(value, str) and value:
            return value
    messages = row.get("messages")
    if not isinstance(messages, list):
        return None
    user = next((m.get("content") for m in messages if isinstance(m, dict) and m.get("role") == "user"), None)
    if not isinstance(user, str):
        return None
    return hashlib.sha256(user.encode("utf-8")).hexdigest()


def _license_value(row: dict) -> str | None:
    return _first_string(row, ("license", "spdx", "license_review"))


def _valid_schema(row: dict) -> bool:
    if not isinstance(row.get("record_id"), str) or not row["record_id"]:
        return False
    messages = row.get("messages")
    if not isinstance(messages, list) or len(messages) < 3:
        return False
    roles = [m.get("role") for m in messages[:3] if isinstance(m, dict)]
    if roles != list(REQUIRED_ROLES):
        return False
    return all(isinstance(m.get("content"), str) and m["content"].strip() for m in messages[:3])


def audit_sources(name: str, sources: list[Path], license_evidence: bool = False) -> dict:
    record_ids: set[str] = set()
    input_hashes: set[str] = set()
    input_target_hashes: set[str] = set()
    input_to_targets: dict[str, set[str]] = defaultdict(set)
    split_ids: dict[str, set[str]] = defaultdict(set)
    split_repositories: dict[str, set[str]] = defaultdict(set)
    split_inputs: dict[str, set[str]] = defaultdict(set)
    token_values: list[int] = []
    split_counts = Counter()
    issues = Counter()
    records = 0
    license_values = Counter()

    for source in sources:
        for inferred_split, row in _iter_source(source):
            records += 1
            if "__invalid_json__" in row:
                issues["invalid_json"] += 1
                continue
            if not _valid_schema(row):
                issues["invalid_schema"] += 1
            record_id = row.get("record_id")
            if isinstance(record_id, str):
                if record_id in record_ids:
                    issues["duplicate_record_ids"] += 1
                record_ids.add(record_id)
            declared_split = row.get("split")
            split = declared_split if declared_split in SPLITS else inferred_split
            if declared_split in SPLITS and inferred_split in SPLITS and declared_split != inferred_split:
                issues["split_filename_mismatch"] += 1
            split_counts[split] += 1
            if isinstance(record_id, str):
                split_ids[split].add(record_id)
            repo = _repository(row)
            if repo:
                split_repositories[split].add(repo)
            input_hash = _input_hash(row)
            if input_hash:
                input_hashes.add(input_hash)
                split_inputs[split].add(input_hash)
                messages = row.get("messages") if isinstance(row.get("messages"), list) else []
                target = next((m.get("content") for m in messages if isinstance(m, dict) and m.get("role") == "assistant"), "")
                pair_hash = hashlib.sha256((input_hash + "\0" + str(target)).encode("utf-8")).hexdigest()
                if pair_hash in input_target_hashes:
                    issues["duplicate_exact_records"] += 1
                input_target_hashes.add(pair_hash)
                input_to_targets[input_hash].add(str(target))
            value = row.get("token_count")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                token_values.append(int(value))
            else:
                issues["missing_token_count"] += 1
            license_value = _license_value(row)
            if license_value:
                license_values[license_value] += 1
            if row.get("training_ready") is False:
                issues["training_ready_false"] += 1

    overlap: dict[str, list[str]] = {}
    for left, right in (("train", "validation"), ("train", "test"), ("validation", "test")):
        overlap[f"{left}__{right}"] = sorted(split_repositories[left] & split_repositories[right])
        if overlap[f"{left}__{right}"]:
            issues["repository_leakage"] += len(overlap[f"{left}__{right}"])
        input_overlap = split_inputs[left] & split_inputs[right]
        if input_overlap:
            issues["input_leakage"] += len(input_overlap)

    license_status = "evidence_present" if license_evidence else "review_required"
    if license_values and any(value in {"not_evaluated_by_this_script", "pending_review"} for value in license_values):
        license_status = "review_required"
    critical_issue_names = {
        "invalid_json",
        "invalid_schema",
        "duplicate_record_ids",
        "duplicate_exact_records",
        "split_filename_mismatch",
        "repository_leakage",
        "input_leakage",
    }
    quality_failures = sum(issues[name] for name in critical_issue_names)
    return {
        "name": name,
        "sources": [str(path) for path in sources],
        "records": records,
        "splits": {split: split_counts.get(split, 0) for split in SPLITS},
        "single_split_records": split_counts.get("single", 0),
        "token_count": {
            "measured_records": len(token_values),
            "missing_records": issues.get("missing_token_count", 0),
            "minimum": min(token_values) if token_values else None,
            "maximum": max(token_values) if token_values else None,
            "average": round(sum(token_values) / len(token_values), 2) if token_values else None,
        },
        "repository_overlap": overlap,
        "quality": {"passed": quality_failures == 0, "issues": dict(issues), "duplicate_record_ids": issues.get("duplicate_record_ids", 0), "invalid_records": issues.get("invalid_schema", 0) + issues.get("invalid_json", 0)},
        "duplicate_input_groups": sum(1 for targets in input_to_targets.values() if len(targets) > 1),
        "license": {"status": license_status, "record_values": dict(license_values)},
        "license_evidence_present": bool(license_evidence),
    }


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
