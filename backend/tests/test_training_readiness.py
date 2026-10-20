from pathlib import Path
import hashlib
import json

import pytest

from fastapi.testclient import TestClient

from app.main import app
import app.sandbox as sandbox
from app.training_readiness import build_training_readiness


def _write_json(path: Path, value) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _bundle(root: Path, name="selected", *, approved=True, license_required=True,
            license_approved=True, token_max=2048) -> dict:
    directory = root / "datasets" / name
    directory.mkdir(parents=True)
    archive = directory / "agent.zip"
    archive.write_bytes(b"zip-placeholder")
    manifest = {
        "status": "approved_for_training" if license_approved else "candidate_pending_license_review",
        "training_policy": {"license_review_required": license_required},
        "license_review": "license-review.json",
        "datasets": {"agent": {
            "token_count": {"maximum": token_max, "missing_records": 0},
            "license": {"status": "approved" if license_approved else "review_required"},
            "license_evidence_present": license_approved,
        }},
        # The legacy gate resolves archive paths from the project root.
        "build_stats": {"agent": {"archive": (
            f"datasets/{name}/agent.zip" if name == "final-clean-2" else "agent.zip"
        )}},
    }
    _write_json(directory / "license-review.json", {"entries": [{
        "dataset": "agent", "status": "approved" if license_approved else "pending_file_level_review",
        "evidence": "reviewed source",
    }]})
    manifest_digest=_write_json(directory / "manifest.json",manifest)
    return {
        "manifest": f"datasets/{name}/manifest.json",
        "manifest_sha256": manifest_digest,
        "semantic_readiness": f"datasets/{name}/semantic-readiness.json",
        "semantic_readiness_sha256": _write_json(
            directory / "semantic-readiness.json", {"training_approved": approved,'manifest_sha256':manifest_digest}),
    }


def _activate(root: Path, pointer) -> None:
    _write_json(root / "training" / "active-bundle.json", pointer)


def test_unrelated_semantic_approval_cannot_approve_selected_manifest(tmp_path):
    pointer=_bundle(tmp_path,'selected',license_required=False)
    other=_bundle(tmp_path,'other',license_required=False,token_max=1024)
    pointer['semantic_readiness']=other['semantic_readiness']
    pointer['semantic_readiness_sha256']=other['semantic_readiness_sha256']
    _activate(tmp_path,pointer)
    assert build_training_readiness(tmp_path).ready is False


def test_explicit_wrong_semantic_manifest_digest_is_not_approval(tmp_path):
    pointer=_bundle(tmp_path,license_required=False)
    pointer['semantic_readiness_sha256']=_write_json(tmp_path/pointer['semantic_readiness'],
        {'training_approved':True,'manifest_sha256':'0'*64})
    _activate(tmp_path,pointer)
    assert build_training_readiness(tmp_path).ready is False


def test_gate_must_use_verified_manifest_snapshot(tmp_path,monkeypatch):
    import app.training_readiness as module
    pointer=_bundle(tmp_path,license_required=False,token_max=9000)
    _activate(tmp_path,pointer)
    original=module.validate_manifest
    def replace_before_validation(path,**kwargs):
        data=json.loads(path.read_bytes());data['datasets']['agent']['token_count']['maximum']=2048
        path.write_text(json.dumps(data))
        return original(path,**kwargs)
    monkeypatch.setattr(module,'validate_manifest',replace_before_validation)
    assert build_training_readiness(tmp_path).ready is False


def test_readiness_supports_python_without_path_is_junction(tmp_path,monkeypatch):
    pointer = _bundle(tmp_path)
    _activate(tmp_path,pointer)
    for cls in type(tmp_path).__mro__:
        if 'is_junction' in cls.__dict__:
            monkeypatch.delattr(cls,'is_junction')
    assert build_training_readiness(tmp_path).ready is True


def test_active_bundle_overrides_legacy_and_does_not_write(tmp_path: Path, monkeypatch):
    _bundle(tmp_path, "final-clean-2", license_approved=False)
    pointer = _bundle(tmp_path)
    _activate(tmp_path, pointer)
    before = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)

    response = TestClient(app).get("/api/training/readiness")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "ready": True, "errors": [], "datasets": ["agent"]}
    assert before == {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}


@pytest.mark.parametrize("approval", [False, None, 0, 1, "true", [], {}])
def test_active_bundle_requires_exact_semantic_true(tmp_path: Path, approval):
    pointer = _bundle(tmp_path, approved=approval)
    _activate(tmp_path, pointer)

    result = build_training_readiness(tmp_path)

    assert result.status == "blocked"
    assert result.ready is False
    assert "semantic_review_pending" in result.errors
    assert result.datasets == ["agent"]


def test_active_bundle_requires_semantic_approval_field(tmp_path: Path):
    pointer = _bundle(tmp_path)
    pointer["semantic_readiness_sha256"] = _write_json(
        tmp_path / pointer["semantic_readiness"], {"status": "approved_for_training"})
    _activate(tmp_path, pointer)
    assert build_training_readiness(tmp_path).errors == ["semantic_review_pending"]


@pytest.mark.parametrize("license_required,license_approved,token_max,expected", [
    (False, False, 2048, []),
    (True, False, 2048, ["license_review_required", "agent:approval_missing", "agent:license_not_approved"]),
    (False, False, 2049, ["agent:token_budget_exceeded"]),
])
def test_active_bundle_preserves_token_and_license_policy(
        tmp_path: Path, license_required, license_approved, token_max, expected):
    pointer = _bundle(tmp_path, license_required=license_required,
                      license_approved=license_approved, token_max=token_max)
    _activate(tmp_path, pointer)
    result = build_training_readiness(tmp_path)
    assert set(result.errors) == set(expected)
    assert result.ready is (not expected)


def test_legacy_token_and_license_success_requires_semantic_approval(tmp_path: Path):
    pointer = _bundle(tmp_path, "final-clean-2")
    (tmp_path / pointer["semantic_readiness"]).unlink()
    result = build_training_readiness(tmp_path)
    assert result.status == "blocked"
    assert result.ready is False
    assert result.errors == ["semantic_review_pending"]
    assert result.datasets == ["agent"]


def test_no_pointer_does_not_select_newest_bundle(tmp_path: Path):
    _bundle(tmp_path, "newest-20991231")
    assert build_training_readiness(tmp_path).model_dump() == {
        "status": "unavailable", "ready": False, "errors": ["manifest_missing"], "datasets": [],
    }


@pytest.mark.parametrize("field", ["manifest", "semantic_readiness"])
@pytest.mark.parametrize("unsafe", [
    "../private-secret.json", "datasets/../private-secret.json",
    "datasets/selected/../../private-secret.json", "/private-secret.json",
    "C:/private-secret.json", "C:private-secret.json", "\\\\server\\private-secret.json",
    "datasets\\..\\private-secret.json", "training/private-secret.json",
    "datasets/selected/manifest.json:private-secret", "", None, [],
])
def test_pointer_rejects_unsafe_paths_without_leaking(tmp_path: Path, field, unsafe):
    _bundle(tmp_path, "final-clean-2")
    pointer = _bundle(tmp_path)
    pointer[field] = unsafe
    _activate(tmp_path, pointer)
    result = build_training_readiness(tmp_path)
    assert result.status == "unavailable"
    assert result.ready is False
    assert result.errors == ["active_bundle_invalid"]
    assert result.datasets == []
    assert "private-secret" not in result.model_dump_json()
    assert str(tmp_path) not in result.model_dump_json()


@pytest.mark.parametrize("field", ["manifest_sha256", "semantic_readiness_sha256"])
@pytest.mark.parametrize("digest", ["0" * 64, "not-a-hash-private-secret", None, 123])
def test_pointer_rejects_bad_hashes_without_falling_back(tmp_path: Path, field, digest):
    _bundle(tmp_path, "final-clean-2")
    pointer = _bundle(tmp_path)
    pointer[field] = digest
    _activate(tmp_path, pointer)
    result = build_training_readiness(tmp_path)
    assert result.model_dump() == {
        "status": "unavailable", "ready": False, "errors": ["active_bundle_invalid"], "datasets": [],
    }


@pytest.mark.parametrize("value", [None, [], {}, "private-secret", {"manifest": "datasets/selected/manifest.json"}])
def test_pointer_rejects_invalid_schema(tmp_path: Path, value):
    _bundle(tmp_path, "final-clean-2")
    _activate(tmp_path, value)
    assert build_training_readiness(tmp_path).errors == ["active_bundle_invalid"]


@pytest.mark.parametrize("target", ["pointer", "manifest", "semantic_readiness"])
@pytest.mark.parametrize("contents", [b"{private-secret", b"\xff", b"[]", b"null"])
def test_invalid_json_artifacts_fail_closed(tmp_path: Path, target, contents):
    pointer = _bundle(tmp_path)
    if target == "pointer":
        _activate(tmp_path, pointer)
        path = tmp_path / "training" / "active-bundle.json"
    else:
        path = tmp_path / pointer[target]
    path.write_bytes(contents)
    if target != "pointer":
        pointer[target + "_sha256"] = hashlib.sha256(contents).hexdigest()
        _activate(tmp_path, pointer)
    result = build_training_readiness(tmp_path)
    assert result.status == "unavailable"
    assert result.errors == ["active_bundle_invalid"]


@pytest.mark.parametrize("field", ["manifest", "semantic_readiness"])
def test_pointer_missing_artifact_fails_closed(tmp_path: Path, field):
    pointer = _bundle(tmp_path)
    (tmp_path / pointer[field]).unlink()
    _activate(tmp_path, pointer)
    assert build_training_readiness(tmp_path).errors == ["active_bundle_invalid"]


@pytest.mark.parametrize("target", ["pointer", "manifest", "semantic_readiness", "bundle_directory"])
def test_pointer_rejects_symlinks_even_with_matching_hashes(tmp_path: Path, target):
    pointer = _bundle(tmp_path)
    _activate(tmp_path, pointer)
    path = (tmp_path / "training" / "active-bundle.json" if target == "pointer" else
            tmp_path / "datasets" / "selected" if target == "bundle_directory" else
            tmp_path / pointer[target])
    moved = path.with_name("private-secret")
    path.rename(moved)
    try:
        path.symlink_to(moved, target_is_directory=moved.is_dir())
    except OSError as error:
        if getattr(error, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege unavailable")
        raise
    assert build_training_readiness(tmp_path).errors == ["active_bundle_invalid"]


def test_training_readiness_is_read_only_and_fail_closed(tmp_path: Path, monkeypatch):
    dataset_dir = tmp_path / "datasets" / "final-clean-2"
    dataset_dir.mkdir(parents=True)
    (dataset_dir / "manifest.json").write_text(
        '{"status":"candidate_pending_license_review",'
        '"license_review":"license-review.json",'
        '"datasets":{"agent":{"token_count":{"maximum":2048,"missing_records":0},'
        '"license":{"status":"review_required"},"license_evidence_present":false}},'
        '"build_stats":{"agent":{"archive":"agent.zip"}}}',
        encoding="utf-8",
    )
    (dataset_dir / "license-review.json").write_text(
        '{"status":"review_required","entries":[{"dataset":"agent",'
        '"status":"pending_file_level_review","evidence":"source"}]}',
        encoding="utf-8",
    )
    (dataset_dir / "agent.zip").write_bytes(b"zip")
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)

    response = TestClient(app).get("/api/training/readiness")

    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is False
    assert body["status"] == "blocked"
    assert "license_review_required" in body["errors"]
    assert "agent:approval_missing" in body["errors"]


def test_training_readiness_reports_missing_manifest(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)

    response = TestClient(app).get("/api/training/readiness")

    assert response.status_code == 200
    assert response.json() == {
        "status": "unavailable",
        "ready": False,
        "errors": ["manifest_missing"],
        "datasets": [],
    }
