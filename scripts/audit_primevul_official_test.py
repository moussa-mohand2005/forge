"""Audit the Code Analysis candidate against the pinned official PrimeVul test set."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from huggingface_hub import hf_hub_download


ROOT = Path(__file__).resolve().parents[1]
SOURCE_ID = "colin/PrimeVul"
REVISION = "4fd7158322872d711e90f091dbd8673ef32cb1be"
SOURCE_DIR = ROOT / "datasets" / "primevul-official-source-20261117"
CANDIDATE = ROOT / "datasets" / "training-candidate-assembled-20261118" / "code-analysis"
REPORT = ROOT / "datasets" / "primevul-official-source-20261117" / "test-overlap-report.json"


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    prior = json.loads(REPORT.read_text(encoding="utf-8")) if REPORT.is_file() else {}
    source_path = Path(hf_hub_download(repo_id=SOURCE_ID, repo_type="dataset",
                                      filename="primevul_test.jsonl", revision=REVISION,
                                      local_dir=SOURCE_DIR))
    projects, functions = set(), set()
    source_rows = 0
    with source_path.open("r", encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            projects.add(str(row.get("project") or "").strip().lower())
            functions.add(norm(row.get("func", "")))
            source_rows += 1
    project_bytes = "".join(f"{p}\n" for p in sorted(projects)).encode("utf-8")
    project_list = SOURCE_DIR / "primevul-test-projects.txt"
    project_list.write_bytes(project_bytes)

    candidate = {}
    for split in ("train", "validation"):
        rows = [json.loads(line) for line in (CANDIDATE / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()]
        row_projects, exact_matches, rows_from_test_projects = set(), 0, 0
        for row in rows:
            row_projects.add(str(row.get("group") or "").strip().lower())
            if str(row.get("group") or "").strip().lower() in projects:
                rows_from_test_projects += 1
            user = row["messages"][1]["content"]
            code = user.split("\n", 1)[1] if "\n" in user else user
            if norm(code) in functions:
                exact_matches += 1
        candidate[split] = {"records": len(rows), "projects": len(row_projects),
                            "shared_official_test_projects": len(row_projects & projects),
                            "rows_from_official_test_projects": rows_from_test_projects,
                            "exact_function_matches": exact_matches}

    report = {"source": SOURCE_ID, "revision": REVISION,
              "file": "primevul_test.jsonl", "file_bytes": source_path.stat().st_size,
              "file_sha256": file_hash(source_path),
              "official_test_rows": source_rows,
              "official_test_projects": len(projects),
              "official_test_project_list_sha256": hashlib.sha256(project_bytes).hexdigest(),
              "candidate": candidate,
              "matching": "project exact (PrimeVul project); exact function after whitespace normalization",
              "audit_mutates_candidate": False,
              "exclusion_applied": prior.get("exclusion_applied", False),
              "excluded_rows_by_split": prior.get("excluded_rows_by_split"),
              "exclusion_project_list_sha256": prior.get("exclusion_project_list_sha256")}
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    manifest_path = SOURCE_DIR / "source-manifest.json"
    source_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source_manifest.setdefault("files", {})["primevul_test.jsonl"] = {
        "bytes": source_path.stat().st_size, "sha256": report["file_sha256"],
        "role": "audit-only official benchmark test; excluded from candidate"}
    manifest_path.write_text(json.dumps(source_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
