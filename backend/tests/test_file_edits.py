import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.file_edits import FileEditRequest, apply_file_edit
from app.main import app


def configure_root(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.sandbox.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("app.file_edits.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("app.file_edits.EDIT_AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr("app.file_edits.EDIT_AUDIT_FILE", tmp_path / "audit" / "file-edits.jsonl")
    monkeypatch.setattr("app.file_edits.BACKUP_DIR", tmp_path / "backups")


def test_applies_exactly_one_replacement_and_creates_backup(tmp_path: Path, monkeypatch):
    configure_root(tmp_path, monkeypatch)
    target = tmp_path / "src"
    target.mkdir()
    (target / "math.ts").write_text("const value = 1;\n", encoding="utf-8")

    result = apply_file_edit(FileEditRequest(
        workspace_path=".",
        file_path="src/math.ts",
        expected_text="const value = 1;",
        replacement_text="const value = 2;",
        approved=True,
    ))

    assert result.status == "applied"
    assert (target / "math.ts").read_text(encoding="utf-8") == "const value = 2;\n"
    assert result.backup_id
    audit = json.loads((tmp_path / "audit" / "file-edits.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert audit["status"] == "applied"


def test_rejects_ambiguous_replacement_without_changing_file(tmp_path: Path, monkeypatch):
    configure_root(tmp_path, monkeypatch)
    (tmp_path / "sample.py").write_text("value = 1\nvalue = 1\n", encoding="utf-8")

    result = apply_file_edit(FileEditRequest(
        workspace_path=".",
        file_path="sample.py",
        expected_text="value = 1",
        replacement_text="value = 2",
        approved=True,
    ))

    assert result.status == "conflict"
    assert "value = 1\nvalue = 1" in (tmp_path / "sample.py").read_text(encoding="utf-8")


def test_rejects_sensitive_paths():
    with pytest.raises(ValueError, match="sensitive"):
        FileEditRequest(
            workspace_path=".",
            file_path=".env",
            expected_text="TOKEN=x",
            replacement_text="TOKEN=y",
            approved=True,
        )


def test_rejects_unapproved_edit(tmp_path: Path, monkeypatch):
    configure_root(tmp_path, monkeypatch)
    result = apply_file_edit(FileEditRequest(
        workspace_path=".",
        file_path="sample.py",
        expected_text="old",
        replacement_text="new",
        approved=False,
    ))

    assert result.status == "rejected"


def test_api_requires_approval_and_applies_approved_edit(tmp_path: Path, monkeypatch):
    configure_root(tmp_path, monkeypatch)
    (tmp_path / "sample.py").write_text("value = 1\n", encoding="utf-8")
    client = TestClient(app)

    denied = client.post("/api/files/edit", json={
        "workspace_path": ".", "file_path": "sample.py", "expected_text": "value = 1", "replacement_text": "value = 2", "approved": False,
    })
    assert denied.status_code == 409

    applied = client.post("/api/files/edit", json={
        "workspace_path": ".", "file_path": "sample.py", "expected_text": "value = 1", "replacement_text": "value = 2", "approved": True,
    })
    assert applied.status_code == 200
    assert applied.json()["status"] == "applied"


def test_lf_proposal_applies_to_a_crlf_file_and_keeps_crlf(tmp_path: Path, monkeypatch):
    # found by the end-to-end run of 26/11/2026: model diffs use "\n", Windows files use "\r\n"
    configure_root(tmp_path, monkeypatch)
    (tmp_path / "calc.py").write_bytes(b"def divide(a, b):\r\n    return a / b\r\n")
    result = apply_file_edit(FileEditRequest(
        workspace_path=".", file_path="calc.py",
        expected_text="def divide(a, b):\n    return a / b",
        replacement_text="def divide(a, b):\n    if b == 0:\n        raise ValueError('division by zero')\n    return a / b",
        approved=True,
    ))
    assert result.status == "applied"
    assert (tmp_path / "calc.py").read_bytes() == (
        b"def divide(a, b):\r\n    if b == 0:\r\n        raise ValueError('division by zero')\r\n    return a / b\r\n")
