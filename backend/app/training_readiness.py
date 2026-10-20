"""Read-only readiness status for the final training gate."""

from __future__ import annotations

from pathlib import Path, PureWindowsPath
import hashlib
import stat
import sys
import json
from typing import Any

from pydantic import BaseModel, Field

# The API is also imported by standalone scripts launched from `scripts/`.
# Make the repository-root training utilities available in that mode without
# requiring an installed package or changing the user's environment.
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from training.validate_license_review import validate_license_review
from training.validate_training_gate import validate_manifest


class TrainingReadiness(BaseModel):
    status: str
    ready: bool
    errors: list[str] = Field(default_factory=list)
    datasets: list[str] = Field(default_factory=list)


def _reject_links(root: Path, path: Path) -> None:
    """Check every component, including dangling links and Windows junctions."""
    current = root
    for part in path.relative_to(root).parts:
        current = current / part
        try:
            attributes = getattr(current.lstat(), 'st_file_attributes', 0)
        except FileNotFoundError:
            attributes = 0
        if current.is_symlink() or attributes & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0):
            raise ValueError("linked_path")


def _dataset_path(root: Path, value: Any) -> Path:
    if not isinstance(value, str) or not value or "\x00" in value or ":" in value:
        raise ValueError("invalid_path")
    windows_path = PureWindowsPath(value)
    parts = value.replace("\\", "/").split("/")
    if (windows_path.drive or windows_path.root or parts[0] != "datasets"
            or len(parts) < 3 or any(part in {"", ".", ".."} for part in parts)):
        raise ValueError("invalid_path")
    path = root.joinpath(*parts)
    _reject_links(root, path)
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root / "datasets") or not resolved.is_file():
        raise ValueError("invalid_path")
    return resolved


def _json_object(contents: bytes) -> dict[str, Any]:
    value = json.loads(contents.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("invalid_object")
    return value


def _verified_artifact(root: Path, pointer: dict[str, Any], field: str) -> tuple[Path, dict[str, Any]]:
    path = _dataset_path(root, pointer.get(field))
    digest = pointer.get(field + "_sha256")
    if (not isinstance(digest, str) or len(digest) != 64
            or any(character not in "0123456789abcdefABCDEF" for character in digest)):
        raise ValueError("invalid_hash")
    contents = path.read_bytes()
    if hashlib.sha256(contents).hexdigest() != digest.lower():
        raise ValueError("hash_mismatch")
    return path, _json_object(contents)


def build_training_readiness(project_root: Path) -> TrainingReadiness:
    project_root = project_root.resolve()
    pointer_path = project_root / "training" / "active-bundle.json"
    active_bundle = False
    semantic_approved = False
    try:
        _reject_links(project_root, pointer_path)
        try:
            pointer_path.lstat()
        except FileNotFoundError:
            pass
        else:
            active_bundle = True
            pointer = _json_object(pointer_path.read_bytes())
            manifest_path, manifest = _verified_artifact(project_root, pointer, "manifest")
            semantic_path, semantic = _verified_artifact(project_root, pointer, "semantic_readiness")
            manifest_hash = pointer['manifest_sha256'].lower()
            semantic_approved = semantic.get("training_approved") is True and semantic.get('manifest_sha256') == manifest_hash
    except (OSError, ValueError, TypeError, RecursionError):
        # Never include pointer values, paths, file contents, or OS error text.
        return TrainingReadiness(status="unavailable", ready=False, errors=["active_bundle_invalid"])

    try:
        if not active_bundle:
            manifest_path = project_root / "datasets" / "final-clean-2" / "manifest.json"
            if not manifest_path.is_file():
                return TrainingReadiness(status="unavailable", ready=False, errors=["manifest_missing"])
            manifest_bytes = manifest_path.read_bytes()
            manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
            manifest = _json_object(manifest_bytes)
            semantic_path = manifest_path.with_name("semantic-readiness.json")
            if semantic_path.is_file():
                _reject_links(project_root, semantic_path)
                semantic = _json_object(semantic_path.read_bytes())
                semantic_approved = semantic.get("training_approved") is True and semantic.get('manifest_sha256') == manifest_hash
        policy = manifest.get("training_policy") if isinstance(manifest.get("training_policy"), dict) else {}
        license_required = policy.get("license_review_required", True) is not False
        license_result: dict[str, Any] = validate_license_review(manifest_path,manifest_data=manifest) if license_required else {"errors": [], "datasets": []}
        gate_result: dict[str, Any] = validate_manifest(manifest_path,manifest_data=manifest)
        if hashlib.sha256(manifest_path.read_bytes()).hexdigest() != manifest_hash:
            raise ValueError('manifest_changed')
        if active_bundle and hashlib.sha256(semantic_path.read_bytes()).hexdigest() != pointer['semantic_readiness_sha256'].lower():
            raise ValueError('semantic_changed')
    except (OSError, ValueError, TypeError, RecursionError) as error:
        error_code = "active_bundle_invalid" if active_bundle else f"manifest_invalid:{type(error).__name__}"
        return TrainingReadiness(status="unavailable", ready=False, errors=[error_code])
    errors = list(dict.fromkeys([*license_result.get("errors", []), *gate_result.get("errors", [])]))
    if not semantic_approved:
        errors.append("semantic_review_pending")
    datasets = sorted(set(license_result.get("datasets", [])) | set(gate_result.get("datasets", [])))
    return TrainingReadiness(
        status="ready" if not errors else "blocked",
        ready=not errors,
        errors=errors,
        datasets=datasets,
    )
