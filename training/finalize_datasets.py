"""Create the final code-analysis split and write the Kaggle upload manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path

from final_dataset_audit import audit_sources, write_json


ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "datasets" / "agents"
FINAL = ROOT / "datasets" / "final"


def _group(row: dict) -> str:
    meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    for container in (meta, row):
        for key in ("repository", "repo", "repo_url", "repository_url", "project", "proj"):
            value = container.get(key) if isinstance(container, dict) else None
            if isinstance(value, str) and value.strip():
                return value.strip()
    messages = row.get("messages")
    user = next((m.get("content") for m in messages or [] if isinstance(m, dict) and m.get("role") == "user"), "")
    return hashlib.sha256(user.encode("utf-8")).hexdigest()


def _split_for_group(group: str) -> str:
    bucket = int(hashlib.sha256(group.encode("utf-8")).hexdigest()[:8], 16) % 100
    return "train" if bucket < 80 else "validation" if bucket < 90 else "test"


def prepare_code_analysis() -> list[Path]:
    source = PROCESSED / "code-analysis" / "processed" / "cvefixes-15554-clean.jsonl"
    target = FINAL / "code-analysis"
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite existing final directory: {target}")
    temporary = Path(tempfile.mkdtemp(prefix="code-analysis-final-", dir=str(FINAL.parent)))
    handles = {split: (temporary / f"{split}.jsonl").open("w", encoding="utf-8") for split in ("train", "validation", "test")}
    counts = {split: 0 for split in handles}
    try:
        with source.open("r", encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                row = json.loads(line)
                split = _split_for_group(_group(row))
                row["split"] = split
                handles[split].write(json.dumps(row, ensure_ascii=False) + "\n")
                counts[split] += 1
    finally:
        for handle in handles.values():
            handle.close()
    (temporary / "split-summary.json").write_text(json.dumps(counts, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, target)
    return [target / f"{split}.jsonl" for split in ("train", "validation", "test")]


def existing_sources() -> dict[str, list[Path]]:
    return {
        "code-review-code-refinement": [PROCESSED / "code-review" / "processed" / "code_refinement-clean.zip"],
        "code-review-comment-generation": [PROCESSED / "code-review" / "processed" / "comment_generation-clean.zip"],
        "code-review-diff-quality": [PROCESSED / "code-review" / "processed" / "diff_quality-clean.zip"],
        "debugging": [PROCESSED / "debugging" / "processed" / "swe-gym-debugging-clean.zip"],
        "devops": [PROCESSED / "devops" / "processed" / "nl2bash-clean.zip"],
        "documentation": [PROCESSED / "documentation" / "processed" / "javascript-documentation-clean.zip"],
        "test-generation": [PROCESSED / "test-generation" / "processed" / "methods2test-clean.zip"],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=FINAL / "manifest.json")
    args = parser.parse_args()
    FINAL.mkdir(parents=True, exist_ok=True)
    code_sources = prepare_code_analysis()
    all_sources = {"code-analysis": code_sources, **existing_sources()}
    audit = {}
    for name, sources in all_sources.items():
        audit[name] = audit_sources(name, sources, license_evidence=False)
    manifest = {
        "version": 1,
        "status": "candidate_pending_license_review" if any(v["license"]["status"] != "evidence_present" for v in audit.values()) else "ready_for_kaggle",
        "upload_policy": "Upload only the listed processed/final files; do not upload raw archives, temporary reports, or benchmark data.",
        "datasets": audit,
    }
    write_json(args.output, manifest)
    print(json.dumps({"manifest": str(args.output), "datasets": list(audit), "status": manifest["status"]}, indent=2))


if __name__ == "__main__":
    main()
