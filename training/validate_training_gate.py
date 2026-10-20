"""Fail-closed validation for final archives immediately before fine-tuning."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any


def _resolve_archive(root: Path, value: str) -> Path:
    normalized = value.replace("\\", os.sep)
    path = Path(normalized)
    return path if path.is_absolute() else root / path


def validate_manifest(manifest_path: Path, *, max_tokens: int = 2048, manifest_data: dict[str, Any] | None = None) -> dict[str, Any]:
    manifest = manifest_data if manifest_data is not None else json.loads(manifest_path.read_text(encoding="utf-8"))
    root = manifest_path.parents[2] if manifest_path.parent.name == "final-clean-2" else manifest_path.parent
    errors: list[str] = []
    datasets = manifest.get("datasets")
    if not isinstance(datasets, dict) or not datasets:
        return {"ready": False, "errors": ["datasets_missing"], "datasets": []}
    policy = manifest.get("training_policy") if isinstance(manifest.get("training_policy"), dict) else {}
    license_required = policy.get("license_review_required", True) is not False
    if license_required and manifest.get("status") != "approved_for_training":
        errors.append("license_review_required")

    accepted: list[str] = []
    build_stats = manifest.get("build_stats") if isinstance(manifest.get("build_stats"), dict) else {}
    for name, details in datasets.items():
        if not isinstance(details, dict):
            errors.append(f"{name}:invalid_manifest_entry")
            continue
        stats = details.get("token_count") if isinstance(details.get("token_count"), dict) else {}
        if stats.get("missing_records", 0):
            errors.append(f"{name}:missing_token_count")
        maximum = stats.get("maximum")
        if not isinstance(maximum, int) or maximum > max_tokens:
            errors.append(f"{name}:token_budget_exceeded")
        license_info = details.get("license") if isinstance(details.get("license"), dict) else {}
        if license_required and (license_info.get("status") != "approved" or details.get("license_evidence_present") is not True):
            errors.append(f"{name}:license_not_approved")
        build = build_stats.get(name) if isinstance(build_stats, dict) else None
        archive_value = build.get("archive") if isinstance(build, dict) else None
        if not isinstance(archive_value, str) or not _resolve_archive(root, archive_value).is_file():
            errors.append(f"{name}:archive_missing")
        if not any(error.startswith(f"{name}:") for error in errors):
            accepted.append(name)
    return {"ready": not errors, "errors": errors, "datasets": accepted}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--max-tokens", type=int, default=2048)
    args = parser.parse_args()
    result = validate_manifest(args.manifest, max_tokens=args.max_tokens)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
