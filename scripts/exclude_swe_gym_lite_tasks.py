"""Remove SWE-Gym-Lite benchmark task IDs from the Debugging candidate."""
from __future__ import annotations

import hashlib
import json
import os
import random
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "datasets" / "swe-task-benchmark-audit-20261118"
CANDIDATE = ROOT / "datasets" / "training-candidate-assembled-20261118"
AGENT_DIR = CANDIDATE / "debugging"
REPORT_PATH = OUT / "audit-report.json"
HELDOUT_PATH = OUT / "heldout-instance-ids.txt"
SAMPLE_PATH = ROOT / "docs" / "section1-audit-20261117" / "semantic-review-sample.jsonl"
SEED = 20261124


def main() -> None:
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    if report.get("exclusion_applied"):
        raise SystemExit("SWE-Gym-Lite exclusion already applied")
    heldout = {line.strip() for line in HELDOUT_PATH.read_text(encoding="utf-8").splitlines() if line.strip()}
    heldout_hash = hashlib.sha256(HELDOUT_PATH.read_bytes()).hexdigest()
    status_path = CANDIDATE / "candidate-status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    rows_by_split, specs, excluded, groups = {}, {}, {}, {}
    staged = {}
    for split in ("train", "validation", "test"):
        source = AGENT_DIR / f"{split}.jsonl"
        rows, kept, removed = [], [], []
        for line in source.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            rows.append(row)
            if str(row.get("id") or "") in heldout:
                removed.append(row)
            else:
                kept.append(row)
        temp = AGENT_DIR / f".{split}.swe-bench-filter.tmp"
        digest = hashlib.sha256()
        with temp.open("w", encoding="utf-8", newline="\n") as stream:
            for row in kept:
                line = json.dumps(row, ensure_ascii=False) + "\n"
                stream.write(line)
                digest.update(line.encode("utf-8"))
        group_set = {str(row.get("group") or row.get("repo_name") or "").lower() for row in kept}
        spec = {"file": source.name, "records": len(kept), "sha256": digest.hexdigest(),
                "groups": len(group_set),
                "repositories": len({str(row.get("repo_name") or "").lower() for row in kept})}
        staged[split] = (temp, source)
        rows_by_split[split], groups[split], specs[split] = kept, group_set, spec
        excluded[split] = {"before": len(rows), "removed": len(removed), "after": len(kept),
                           "removed_ids": sorted(str(row.get("id")) for row in removed)}

    overlap = {"train_validation": len(groups["train"] & groups["validation"]),
               "train_test": len(groups["train"] & groups["test"]),
               "validation_test": len(groups["validation"] & groups["test"])}
    if any(overlap.values()):
        raise SystemExit(f"Debugging group overlap after task exclusion: {overlap}")
    for temp, target in staged.values():
        os.replace(temp, target)

    manifest_path = AGENT_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["splits"] = specs
    manifest["external_benchmark_exclusion"] = {
        "heldout_ids_sha256": heldout_hash,
        "benchmark_sources": ["princeton-nlp/SWE-bench test", "princeton-nlp/SWE-bench_Verified test", "SWE-Gym/SWE-Gym-Lite"],
        "removed_candidate_rows": sum(item["removed"] for item in excluded.values()),
        "removed_task_ids_by_split": {s: item["removed_ids"] for s, item in excluded.items()},
        "policy": "exclude exact held-out instance IDs from all candidate splits"}
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    status["agents"]["debugging"] = specs
    status["debugging_benchmark_exclusion"] = {
        "heldout_ids_sha256": heldout_hash,
        "removed_rows_by_split": {s: item["removed"] for s, item in excluded.items()},
        "sources": manifest["external_benchmark_exclusion"]["benchmark_sources"]}
    status["debugging_note"] = (
        f"Excluded {sum(item['removed'] for item in excluded.values())} exact held-out task IDs, "
        "including all SWE-Gym-Lite overlaps; no exact IDs overlap SWE-bench full test or Verified.")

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
    denom = sum(roots.values())
    for agent, root in roots.items():
        plan["agents"][agent]["mix_fraction"] = round(root / denom, 6)
    plan["source_basis_updated"] = "candidate-status.json after SWE-Gym-Lite benchmark-task exclusion"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    sample = [json.loads(line) for line in SAMPLE_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    sample = [item for item in sample if item.get("agent") != "debugging"]
    rng = random.Random(SEED)
    for split in ("train", "validation", "test"):
        kept = rows_by_split[split]
        for index in sorted(rng.sample(range(len(kept)), min(8, len(kept)))):
            sample.append({"agent": "debugging", "split": split, "stratum": "all",
                           "line": index + 1, "record": kept[index],
                           "review": {"input_matches_task": None,
                                      "answer_supported_and_correct": None,
                                      "unsafe_or_hallucinated": None,
                                      "decision": "pending", "notes": ""}})
    with SAMPLE_PATH.open("w", encoding="utf-8", newline="\n") as stream:
        for item in sample:
            stream.write(json.dumps(item, ensure_ascii=False) + "\n")

    status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report["exclusion_applied"] = True
    report["excluded_task_rows_by_split"] = {s: item["removed"] for s, item in excluded.items()}
    report["remaining_rows_by_split"] = {s: item["after"] for s, item in excluded.items()}
    report["remaining_exact_id_matches_by_split"] = {s: 0 for s in excluded}
    report["exclusion_heldout_ids_sha256"] = heldout_hash
    report["candidate_modified"] = True
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"excluded": {s: item["removed"] for s, item in excluded.items()},
                      "remaining": {s: item["after"] for s, item in excluded.items()},
                      "group_overlap_counts": overlap,
                      "report": str(REPORT_PATH)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
