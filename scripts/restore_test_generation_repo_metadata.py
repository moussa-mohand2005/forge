"""Recover TestGenEval repositories encoded in stable SWE-bench-style IDs."""
from __future__ import annotations

import hashlib
import json
import random
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = ROOT / "datasets" / "training-candidate-assembled-20261118"
AGENT_DIR = CANDIDATE / "test-generation"
SAMPLE_PATH = ROOT / "docs" / "section1-audit-20261117" / "semantic-review-sample.jsonl"
ID_PATTERN = re.compile(r"^(.+__.+)-\d+-\d+$")
SEED = 20261120


def main() -> None:
    manifest_path = AGENT_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("repository_group_key") == "repo_name":
        raise SystemExit("Test-generation repository metadata already restored")
    rows_by_split, repo_sets, specs = {}, {}, {}
    for split in ("train", "validation", "test"):
        path = AGENT_DIR / f"{split}.jsonl"
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        repos = set()
        digest = hashlib.sha256()
        with path.open("w", encoding="utf-8", newline="\n") as stream:
            for row in rows:
                item_id = row.get("id")
                match = ID_PATTERN.fullmatch(str(item_id or ""))
                if not match:
                    raise ValueError(f"Cannot recover repository from source id: {item_id!r}")
                repo = match.group(1).replace("__", "/")
                row["repo_name"] = repo
                row["group"] = repo
                row["source_record_id"] = item_id
                row["repo_provenance"] = "recovered from TestGenEval source id owner__repo-issue-pull pattern"
                repos.add(repo.lower())
                line = json.dumps(row, ensure_ascii=False) + "\n"
                stream.write(line)
                digest.update(line.encode("utf-8"))
        rows_by_split[split] = rows
        repo_sets[split] = repos
        specs[split] = {"file": path.name, "records": len(rows), "sha256": digest.hexdigest(),
                        "repositories": len(repos)}

    overlaps = {"train_validation": len(repo_sets["train"] & repo_sets["validation"]),
                "train_test": len(repo_sets["train"] & repo_sets["test"]),
                "validation_test": len(repo_sets["validation"] & repo_sets["test"])}
    if any(overlaps.values()):
        raise SystemExit(f"TestGenEval repositories overlap across candidate splits: {overlaps}")

    manifest["splits"] = specs
    manifest["repository_group_key"] = "repo_name"
    manifest["repository_provenance"] = "Recovered from source instance IDs matching owner__repo-issue-pull."
    manifest["repository_split_integrity"] = {"overlap_counts": overlaps, "verified": True}
    manifest["source_revision"] = None
    manifest["notes"].append("Repository identity restored from source IDs; original source revision was not recorded by the preparation.")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    status_path = CANDIDATE / "candidate-status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    status["agents"]["test-generation"] = specs
    status["test_generation_note"] = ("Repository identities recovered from stable source IDs; "
                                      "split-disjoint for 35 repositories. Original source revision was not recorded.")
    status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    sample = [json.loads(line) for line in SAMPLE_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    sample = [item for item in sample if item.get("agent") != "test-generation"]
    rng = random.Random(SEED)
    for split in ("train", "validation", "test"):
        rows = rows_by_split[split]
        for index in sorted(rng.sample(range(len(rows)), min(8, len(rows)))):
            sample.append({"agent": "test-generation", "split": split, "stratum": "all",
                           "line": index + 1, "record": rows[index],
                           "review": {"input_matches_task": None,
                                      "answer_supported_and_correct": None,
                                      "unsafe_or_hallucinated": None,
                                      "decision": "pending", "notes": ""}})
    with SAMPLE_PATH.open("w", encoding="utf-8", newline="\n") as stream:
        for item in sample:
            stream.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(json.dumps({"splits": specs, "repository_overlap_counts": overlaps,
                      "source_revision_recorded": False}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
