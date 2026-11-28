"""Join prepared NL2SH examples to a pinned source and audit its verified test set."""
from __future__ import annotations

import csv
import hashlib
import json
import random
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE_ID = "westenfelder/NL2SH-ALFA"
REVISION = "a99cb5784cf5c2a42b1cc26c1903d9c3b35206ba"
SOURCE_DIR = ROOT / "datasets" / "nl2sh-alfa-source-20261118"
CANDIDATE = ROOT / "datasets" / "training-candidate-assembled-20261118"
AGENT_DIR = CANDIDATE / "devops"
SAMPLE_PATH = ROOT / "docs" / "section1-audit-20261117" / "semantic-review-sample.jsonl"
SEED = 20261123


def norm(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def candidate_pair(row: dict) -> tuple[str, str]:
    user = row["messages"][1]["content"]
    answer = row["messages"][2]["content"].strip()
    if answer.startswith("```bash\n") and answer.endswith("\n```"):
        answer = answer[len("```bash\n"):-len("\n```")]
    return norm(user), norm(answer)


def main() -> None:
    train_path, test_path = SOURCE_DIR / "train.csv", SOURCE_DIR / "test.csv"
    if not train_path.is_file() or not test_path.is_file():
        raise SystemExit("Pinned NL2SH source CSV files are missing")
    train_pairs, train_meta = {}, {}
    with train_path.open(encoding="utf-8-sig", newline="") as stream:
        for index, row in enumerate(csv.DictReader(stream)):
            key = (norm(row.get("nl", "")), norm(row.get("bash", "")))
            train_pairs.setdefault(key, (index, row))
            train_meta[index] = row
    verified_test = set()
    verified_test_rows = 0
    with test_path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            verified_test.add((norm(row.get("nl", "")), norm(row.get("bash", ""))))
            verified_test_rows += 1

    rows_by_split, specs, group_sets, match_stats = {}, {}, {}, {}
    sample_exclusions = {}
    for split in ("train", "validation", "test"):
        path = AGENT_DIR / f"{split}.jsonl"
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        kept, removed_test = [], 0
        groups = set()
        for row in rows:
            pair = candidate_pair(row)
            if pair in verified_test:
                removed_test += 1
                continue
            try:
                source_index, source_row = train_pairs[pair]
            except KeyError as exc:
                raise SystemExit(f"Could not match DevOps pair to pinned train.csv in {split}: {pair[0]!r}") from exc
            group = "devops-" + source_row["nl"][:20]
            stable = hashlib.sha256(f"{REVISION}:train:{source_index}:{pair[0]}:{pair[1]}".encode()).hexdigest()
            row["id"] = stable
            row["source_row_id"] = f"train:{source_index}"
            row["source_revision"] = REVISION
            row["group"] = group
            row["source_group_key"] = "normalized nl first 20 chars (no natural repository key in source)"
            kept.append(row)
            groups.add(group)
        sample_exclusions[split] = removed_test
        group_sets[split] = groups
        rows_by_split[split] = kept
        digest = hashlib.sha256()
        with path.open("w", encoding="utf-8", newline="\n") as stream:
            for row in kept:
                line = json.dumps(row, ensure_ascii=False) + "\n"
                stream.write(line)
                digest.update(line.encode("utf-8"))
        specs[split] = {"file": path.name, "records": len(kept), "sha256": digest.hexdigest(),
                        "groups": len(groups)}
        match_stats[split] = {"prepared_rows_before": len(rows), "matched_source_train_pairs": len(kept),
                              "official_verified_test_matches_removed": removed_test}

    overlaps = {"train_validation": len(group_sets["train"] & group_sets["validation"]),
                "train_test": len(group_sets["train"] & group_sets["test"]),
                "validation_test": len(group_sets["validation"] & group_sets["test"])}
    if any(overlaps.values()):
        raise SystemExit(f"DevOps preparation groups overlap across splits: {overlaps}")

    manifest_path = AGENT_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["splits"] = specs
    manifest["source_revision"] = REVISION
    manifest["group_key"] = "derived from NL2SH train natural-language prefix; source has no repository field"
    manifest["source_verified_test"] = {"rows": verified_test_rows,
                                        "unique_pairs": len(verified_test),
                                        "matches_removed": sum(sample_exclusions.values()),
                                        "test_csv_sha256": file_hash(test_path)}
    manifest["split_integrity"] = {"group_overlap_counts": overlaps, "verified": True}
    manifest["notes"].append("Rows matched to pinned NL2SH train.csv; official verified test.csv was audited and kept out of candidate.")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    status_path = CANDIDATE / "candidate-status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    status["agents"]["devops"] = specs
    status["devops_note"] = ("All candidate rows matched pinned NL2SH train.csv; "
                             f"{verified_test_rows} verified test rows ({len(verified_test)} unique pairs) were audited and "
                             f"{sum(sample_exclusions.values())} matches removed. This candidate's Test split is resampled from source Train, not the verified source Test.")
    status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    source_manifest = {"dataset": SOURCE_ID, "revision": REVISION,
                       "train_csv": {"bytes": train_path.stat().st_size, "sha256": file_hash(train_path),
                                     "rows": len(train_meta)},
                       "verified_test_csv": {"bytes": test_path.stat().st_size, "sha256": file_hash(test_path),
                                             "rows": verified_test_rows, "unique_pairs": len(verified_test)},
                       "candidate_matches": match_stats,
                       "candidate_group_overlap_counts": overlaps,
                       "license_note": "Dataset card declares MIT; source says train pairs are unverified."}
    (SOURCE_DIR / "source-manifest.json").write_text(
        json.dumps(source_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    plan_path = CANDIDATE / "sampling-plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    roots = {}
    for agent, agent_info in status["agents"].items():
        config = plan["agents"][agent]
        count = agent_info["train"]["records"]
        effective = min(count, int(config["cap"])) if config["cap"] is not None else count
        config["train_total"] = count
        config["effective"] = effective
        config["sqrt_weight"] = round(effective ** 0.5, 3)
        roots[agent] = effective ** 0.5
    denominator = sum(roots.values())
    for agent, root in roots.items():
        plan["agents"][agent]["mix_fraction"] = round(root / denominator, 6)
    plan["source_basis_updated"] = "candidate-status.json after source and verified-test audit"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    sample = [json.loads(line) for line in SAMPLE_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    sample = [item for item in sample if item.get("agent") != "devops"]
    rng = random.Random(SEED)
    for split in ("train", "validation", "test"):
        rows = rows_by_split[split]
        for index in sorted(rng.sample(range(len(rows)), min(8, len(rows)))):
            sample.append({"agent": "devops", "split": split, "stratum": "all",
                           "line": index + 1, "record": rows[index],
                           "review": {"input_matches_task": None,
                                      "answer_supported_and_correct": None,
                                      "unsafe_or_hallucinated": None,
                                      "decision": "pending", "notes": ""}})
    with SAMPLE_PATH.open("w", encoding="utf-8", newline="\n") as stream:
        for item in sample:
            stream.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(json.dumps({"source_revision": REVISION, "candidate_splits": specs,
                      "source_group_overlap_counts": overlaps,
                      "verified_source_test_rows": verified_test_rows,
                      "unique_verified_source_test_pairs": len(verified_test),
                      "candidate_matches_to_verified_test_removed": sample_exclusions,
                      "source_train_rows": len(train_meta)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
