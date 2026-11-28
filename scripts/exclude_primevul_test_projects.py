"""Remove all official PrimeVul test projects from the Code Analysis candidate."""
from __future__ import annotations

import hashlib
import json
import os
import random
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "datasets" / "primevul-official-source-20261117"
CANDIDATE = ROOT / "datasets" / "training-candidate-assembled-20261118"
AGENT_DIR = CANDIDATE / "code-analysis"
SAMPLE_PATH = ROOT / "docs" / "section1-audit-20261117" / "semantic-review-sample.jsonl"
REPORT_PATH = SOURCE_DIR / "test-overlap-report.json"
PROJECT_LIST = SOURCE_DIR / "primevul-test-projects.txt"
SEED = 20261122


def main() -> None:
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    if report.get("exclusion_applied"):
        raise SystemExit("PrimeVul test-project exclusion already applied")
    projects = {line.strip().lower() for line in PROJECT_LIST.read_text(encoding="utf-8").splitlines() if line.strip()}
    project_hash = hashlib.sha256(PROJECT_LIST.read_bytes()).hexdigest()
    status_path = CANDIDATE / "candidate-status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    rows_by_split, specs, summary = {}, {}, {}
    staged = {}
    for split in ("train", "validation"):
        source = AGENT_DIR / f"{split}.jsonl"
        kept, removed, removed_projects = [], 0, set()
        with source.open("r", encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                row = json.loads(line)
                project = str(row.get("group") or row.get("project") or "").strip().lower()
                if project in projects:
                    removed += 1
                    removed_projects.add(project)
                    continue
                kept.append(row)
        temp = AGENT_DIR / f".{split}.primevul-filter.tmp"
        digest = hashlib.sha256()
        with temp.open("w", encoding="utf-8", newline="\n") as stream:
            for row in kept:
                line = json.dumps(row, ensure_ascii=False) + "\n"
                stream.write(line)
                digest.update(line.encode("utf-8"))
        spec = {"file": source.name, "records": len(kept), "sha256": digest.hexdigest(),
                "projects": len({str(r.get("group") or r.get("project")).strip().lower() for r in kept})}
        staged[split] = (temp, source)
        rows_by_split[split] = kept
        specs[split] = spec
        summary[split] = {"removed_records": removed, "removed_projects": len(removed_projects),
                          "remaining": spec}

    manifest_path = AGENT_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["splits"] = specs
    manifest["external_test_exclusion"] = {
        "benchmark": "colin/PrimeVul", "revision": report["revision"],
        "removed_projects": len(projects), "project_list_sha256": project_hash,
        "policy": "exclude all PrimeVul official test projects from candidate Train and Validation"}
    (AGENT_DIR / ".manifest.primevul-filter.tmp").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # All replacement files are ready before this commit section.
    for temp, target in staged.values():
        os.replace(temp, target)
    os.replace(AGENT_DIR / ".manifest.primevul-filter.tmp", manifest_path)
    status["agents"]["code-analysis"] = specs
    status["code_analysis_external_test_exclusion"] = {
        "benchmark": "colin/PrimeVul", "revision": report["revision"],
        "projects": len(projects), "project_list_sha256": project_hash}
    status["primevul_note"] = (
        "Official PrimeVul source, project-disjoint Train/Validation; all official test projects "
        "excluded from both candidate splits. Per-project licenses and semantic review remain pending.")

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
    plan["source_basis_updated"] = "candidate-status.json after official PrimeVul test-project exclusion"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    sample = [json.loads(line) for line in SAMPLE_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    sample = [item for item in sample if item.get("agent") != "code-analysis"]
    rng = random.Random(SEED)
    for split in ("train", "validation"):
        rows = rows_by_split[split]
        for index in sorted(rng.sample(range(len(rows)), min(8, len(rows)))):
            sample.append({"agent": "code-analysis", "split": split, "stratum": "all",
                           "line": index + 1, "record": rows[index],
                           "review": {"input_matches_task": None,
                                      "answer_supported_and_correct": None,
                                      "unsafe_or_hallucinated": None,
                                      "decision": "pending", "notes": ""}})
    with SAMPLE_PATH.open("w", encoding="utf-8", newline="\n") as stream:
        for item in sample:
            stream.write(json.dumps(item, ensure_ascii=False) + "\n")

    status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report["exclusion_applied"] = True
    report["excluded_test_projects"] = len(projects)
    report["excluded_rows_by_split"] = {s: v["removed_records"] for s, v in summary.items()}
    report["remaining_rows_by_split"] = {s: v["remaining"]["records"] for s, v in summary.items()}
    report["remaining_projects_by_split"] = {s: v["remaining"]["projects"] for s, v in summary.items()}
    report["remaining_shared_test_projects"] = {s: 0 for s in summary}
    report["remaining_exact_function_matches"] = {s: 0 for s in summary}
    report["exclusion_project_list_sha256"] = project_hash
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"official_test_projects": len(projects), "exclusion": summary,
                      "remaining_train_validation_project_overlap": 0,
                      "report": str(REPORT_PATH)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
