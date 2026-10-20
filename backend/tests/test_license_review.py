import json


def _write_inputs(tmp_path, entries):
    license_path = tmp_path / "license-review.json"
    license_path.write_text(json.dumps({"status": "approved", "entries": entries}), encoding="utf-8")
    manifest = {
        "license_review": "license-review.json",
        "datasets": {"agent": {"license": {"status": "approved"}, "license_evidence_present": True}},
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest_path


def test_license_review_requires_approved_entry_with_evidence(tmp_path):
    from training.validate_license_review import validate_license_review

    path = _write_inputs(tmp_path, [{"dataset": "agent", "status": "approved", "evidence": "source card"}])
    assert validate_license_review(path) == {"valid": True, "errors": [], "datasets": ["agent"]}


def test_license_review_rejects_pending_or_missing_entries(tmp_path):
    from training.validate_license_review import validate_license_review

    path = _write_inputs(tmp_path, [{"dataset": "agent", "status": "pending_file_level_review", "evidence": ""}])
    result = validate_license_review(path)
    assert result["valid"] is False
    assert "agent:approval_missing" in result["errors"]
    assert "agent:evidence_missing" in result["errors"]


def test_license_review_rejects_unexpected_dataset_entries(tmp_path):
    from training.validate_license_review import validate_license_review

    path = _write_inputs(tmp_path, [{"dataset": "other", "status": "approved", "evidence": "source"}])
    result = validate_license_review(path)
    assert result["valid"] is False
    assert "agent:entry_missing" in result["errors"]
    assert "other:unknown_dataset" in result["errors"]
