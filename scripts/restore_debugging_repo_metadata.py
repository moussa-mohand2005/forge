"""Restore SWE-Gym repository provenance present in Debugging prompts."""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = ROOT / "datasets" / "training-candidate-assembled-20261118"
AGENT_DIR = CANDIDATE / "debugging"
SAMPLE_PATH = ROOT / "docs" / "section1-audit-20261117" / "semantic-review-sample.jsonl"
SEED = 20261118


def main() -> None:
    manifest_path = AGENT_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("repository_group_key") == "repo_name":
        raise SystemExit("Debugging repository metadata already restored")
    split_rows, split_repos, split_specs = {}, {}, {}
    for split in ("train", "validation", "test"):
        path = AGENT_DIR / f"{split}.jsonl"
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        digest = hashlib.sha256()
        with path.open("w", encoding="utf-8", newline="\n") as stream:
            for row in rows:
                user = row["messages"][1]["content"]
                first = user.splitlines()[0] if user.splitlines() else ""
                if not first.startswith("Repository: "):
                    raise ValueError(f"Cannot recover repository unambiguously in {path}")
                repo = first[len("Repository: "):].strip()
                if not repo or "/" not in repo:
                    raise ValueError(f"Invalid repository identity in {path}: {repo!r}")
                row["repo_name"] = repo
                row["group"] = repo
                row["source_record_id"] = row.get("id")
                row["repo_provenance"] = "recovered from preserved Repository prompt prefix"
                line = json.dumps(row, ensure_ascii=False) + "\n"
                stream.write(line)
                digest.update(line.encode("utf-8"))
        split_rows[split] = rows
        split_repos[split] = {row["repo_name"].lower() for row in rows}
        split_specs[split] = {"file": path.name, "records": len(rows),
                              "sha256": digest.hexdigest(), "repositories": len(split_repos[split])}

    overlaps = {"train_validation": sorted(split_repos["train"] & split_repos["validation"]),
                "train_test": sorted(split_repos["train"] & split_repos["test"]),
                "validation_test": sorted(split_repos["validation"] & split_repos["test"])}
    if any(overlaps.values()):
        raise SystemExit(f"Repository overlap detected; metadata restored but split audit failed: {overlaps}")

    manifest["splits"] = split_specs
    manifest["repository_group_key"] = "repo_name"
    manifest["repository_provenance"] = "Recovered from the exact Repository: owner/name prefix retained in each user prompt."
    manifest["repository_split_integrity"] = {"overlap_counts": {key: len(value) for key, value in overlaps.items()},
                                               "verified": True}
    manifest["source_revision"] = None
    manifest["notes"].append("Repository field recovered from preserved prompt; source snapshot revision was not recorded by the original preparation.")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    status_path = CANDIDATE / "candidate-status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    status["agents"]["debugging"] = split_specs
    status["debugging_note"] = ("Repository identities recovered from retained prompt prefixes; "
                                "no repository overlap across candidate splits. Original source revision was not recorded.")
    status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    existing = [json.loads(line) for line in SAMPLE_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    existing = [item for item in existing if item.get("agent") != "debugging"]
    rng = random.Random(SEED + 1)
    for split in ("train", "validation", "test"):
        rows = split_rows[split]
        for index in sorted(rng.sample(range(len(rows)), min(8, len(rows)))):
            existing.append({"agent": "debugging", "split": split, "stratum": "all",
                             "line": index + 1, "record": rows[index],
                             "review": {"input_matches_task": None,
                                        "answer_supported_and_correct": None,
                                        "unsafe_or_hallucinated": None,
                                        "decision": "pending", "notes": ""}})
    with SAMPLE_PATH.open("w", encoding="utf-8", newline="\n") as stream:
        for item in existing:
            stream.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(json.dumps({"splits": split_specs,
                      "repository_overlap_counts": {key: len(value) for key, value in overlaps.items()},
                      "source_revision_recorded": False}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
