"""Bounded audit events that never persist prompts or source text."""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from typing import Any

import app.sandbox as sandbox


_SECRET_RE = re.compile(r"(?i)(token|api[_-]?key|secret|password)=?[^\s,;]+")
_ALLOWED_METADATA = {"tool", "command", "workspace_path", "exit_code", "duration_ms"}


def _path():
    directory = sandbox.PROJECT_ROOT / "backend" / "runtime" / "audit"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "events.jsonl"


def _safe_text(value: str | None, limit: int = 240) -> str:
    if not value:
        return ""
    return _SECRET_RE.sub(r"\1=[redacted]", value)[:limit]


def record_audit_event(operation: str, status: str, request_id: str | None = None, reason: str | None = None, metadata: dict[str, object] | None = None) -> None:
    safe_metadata: dict[str, object] = {}
    for key, value in (metadata or {}).items():
        if key not in _ALLOWED_METADATA:
            continue
        if isinstance(value, list):
            safe_metadata[key] = [_safe_text(str(item), 120) for item in value[:12]]
        elif isinstance(value, (int, float, bool)) or value is None:
            safe_metadata[key] = value
        else:
            safe_metadata[key] = _safe_text(str(value), 240)
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "operation": _safe_text(operation, 80),
        "status": _safe_text(status, 40),
        "request_id": _safe_text(request_id, 80),
        "reason": _safe_text(reason),
        "metadata": safe_metadata,
    }
    try:
        with _path().open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + "\n")
    except OSError:
        return


def audit_summary(limit: int = 1000) -> dict[str, Any]:
    events: list[dict[str, Any]] = []
    path = _path()
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines()[-max(1, min(limit, 1000)):]:
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                events.append(item)
    return {
        "events": len(events),
        "by_operation": dict(sorted(Counter(str(item.get("operation", "unknown")) for item in events).items())),
        "by_status": dict(sorted(Counter(str(item.get("status", "unknown")) for item in events).items())),
        "last_event_at": events[-1].get("timestamp") if events else None,
    }
