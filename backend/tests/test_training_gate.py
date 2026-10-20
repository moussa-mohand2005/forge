import json
from pathlib import Path


def _manifest(tmp_path: Path, *, approved: bool, token_max: int = 10) -> Path:
    archive = tmp_path / "agent.zip"
    archive.write_bytes(b"zip-placeholder")
    data = {
        "status": "approved_for_training" if approved else "candidate_pending_license_review",
        "datasets": {
            "agent": {
                "token_count": {"maximum": token_max, "missing_records": 0},
                "license": {"status": "approved" if approved else "review_required"},
                "license_evidence_present": approved,
            }
        },
        "build_stats": {"agent": {"archive": str(archive)}},
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_training_gate_rejects_pending_license_review(tmp_path: Path):
    from training.validate_training_gate import validate_manifest

    result = validate_manifest(_manifest(tmp_path, approved=False))

    assert result["ready"] is False
    assert "license_review_required" in result["errors"]


def test_training_gate_accepts_approved_budget_safe_manifest(tmp_path: Path):
    from training.validate_training_gate import validate_manifest

    result = validate_manifest(_manifest(tmp_path, approved=True, token_max=2048))

    assert result == {"ready": True, "errors": [], "datasets": ["agent"]}


def test_training_gate_rejects_over_budget_dataset(tmp_path: Path):
    from training.validate_training_gate import validate_manifest

    result = validate_manifest(_manifest(tmp_path, approved=True, token_max=2049))

    assert result["ready"] is False
    assert "agent:token_budget_exceeded" in result["errors"]


def test_training_gate_can_skip_license_review_when_explicitly_configured(tmp_path: Path):
    from training.validate_training_gate import validate_manifest

    manifest_path = _manifest(tmp_path, approved=False, token_max=2048)
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    data["training_policy"] = {"license_review_required": False, "over_budget": "drop"}
    manifest_path.write_text(json.dumps(data), encoding="utf-8")

    result = validate_manifest(manifest_path)

    assert result == {"ready": True, "errors": [], "datasets": ["agent"]}
