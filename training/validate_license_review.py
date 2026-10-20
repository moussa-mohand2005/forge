"""Fail-closed validation for the manual dataset license-review ledger."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def validate_license_review(manifest_path: Path, *, manifest_data: dict[str, Any] | None = None) -> dict[str, Any]:
    manifest = manifest_data if manifest_data is not None else json.loads(manifest_path.read_text(encoding="utf-8"))
    datasets = manifest.get("datasets")
    if not isinstance(datasets, dict) or not datasets:
        return {"valid": False, "errors": ["datasets_missing"], "datasets": []}

    ledger_value = manifest.get("license_review")
    if not isinstance(ledger_value, str) or not ledger_value:
        return {"valid": False, "errors": ["license_review_missing"], "datasets": []}
    ledger_path = Path(ledger_value)
    if not ledger_path.is_absolute():
        ledger_path = manifest_path.parent / ledger_path
    if not ledger_path.is_file():
        return {"valid": False, "errors": ["license_review_file_missing"], "datasets": []}

    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    entries = ledger.get("entries") if isinstance(ledger, dict) else None
    if not isinstance(entries, list):
        return {"valid": False, "errors": ["license_review_entries_missing"], "datasets": []}

    expected = set(datasets)
    seen: set[str] = set()
    errors: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("dataset"), str):
            errors.append("entry_invalid")
            continue
        name = entry["dataset"]
        if name not in expected:
            errors.append(f"{name}:unknown_dataset")
            continue
        if name in seen:
            errors.append(f"{name}:duplicate_entry")
        seen.add(name)
        if entry.get("status") != "approved":
            errors.append(f"{name}:approval_missing")
        if not isinstance(entry.get("evidence"), str) or not entry["evidence"].strip():
            errors.append(f"{name}:evidence_missing")

    for name in sorted(expected - seen):
        errors.append(f"{name}:entry_missing")

    return {"valid": not errors, "errors": errors, "datasets": sorted(expected & seen)}


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    result = validate_license_review(args.manifest)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
