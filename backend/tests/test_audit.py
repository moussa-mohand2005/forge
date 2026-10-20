import json

import app.audit as audit


def test_audit_event_is_bounded_and_redacted(tmp_path, monkeypatch):
    monkeypatch.setattr(audit.sandbox, "PROJECT_ROOT", tmp_path)
    audit.record_audit_event(
        operation="sandbox.run",
        status="rejected",
        request_id="req-1",
        reason="token=abc123 " + "x" * 10_000,
        metadata={"command": ["npm", "test"], "source": "private source"},
    )
    path = tmp_path / "backend" / "runtime" / "audit" / "events.jsonl"
    text = path.read_text(encoding="utf-8")
    assert "abc123" not in text
    assert "private source" not in text
    assert len(text) < 2_000
    assert json.loads(text)["operation"] == "sandbox.run"


def test_audit_summary_counts_recent_events(tmp_path, monkeypatch):
    monkeypatch.setattr(audit.sandbox, "PROJECT_ROOT", tmp_path)
    audit.record_audit_event("sandbox.run", "rejected", "req-1", "approval required")
    audit.record_audit_event("sandbox.run", "completed", "req-2", "done")
    summary = audit.audit_summary()
    assert summary["events"] == 2
    assert summary["by_operation"] == {"sandbox.run": 2}
    assert summary["by_status"] == {"completed": 1, "rejected": 1}
