"""Check that synthetic secrets sent through the real agent path never reach
runtime logs, telemetry or the response (checklist section 9, item 3).

Sends one real request through the API to the local model with fake canaries in
the task, code and context, then scans everything appended under
backend/runtime/ during the call. Fake values only; nothing is executed.

Usage:  python scripts/verify_section9_logs.py --output <report.json>
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
import app.sandbox as sandbox  # noqa: E402

TOKEN = "hf_" + "Section9LogCanary0001"
PASSWORD = "Section9 Log Canary Pass"
# The app writes under its configured workspace root (FORGE_WORKSPACE_ROOT), not this repo.
RUNTIME = sandbox.PROJECT_ROOT / "backend" / "runtime"


def snapshot() -> dict[Path, int]:
    return {p: p.stat().st_size for p in RUNTIME.rglob("*") if p.is_file() and p.suffix in {".jsonl", ".json", ".log"}}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    before = snapshot()
    body = {
        "agent_id": "code-analysis",
        "task": f"Explain this function. My token is {TOKEN}.",
        "code": f'def connect():\n    password = "{PASSWORD}"\n    return password\n',
        "context": f"Deployment note: API_KEY={TOKEN}",
    }
    response = TestClient(app).post("/api/workflows/agent", json=body)
    text = response.text
    time.sleep(3)   # telemetry/task reports are flushed just after the response

    appended = {}
    for path, size in snapshot().items():
        start = before.get(path, 0)
        if size > start:
            with path.open("rb") as stream:
                stream.seek(start)
                appended[str(path.relative_to(RUNTIME)).replace("\\", "/")] = stream.read().decode("utf-8", "replace")

    leaks = {name: [c for c in (TOKEN, PASSWORD) if c in data] for name, data in appended.items()}
    report = {
        "http_status": response.status_code,
        "trace_id": response.headers.get("X-Forge-Request-ID"),
        "response_contains_canary": [c for c in (TOKEN, PASSWORD) if c in text],
        "runtime_files_written": sorted(appended),
        "runtime_bytes_appended": sum(len(v) for v in appended.values()),
        "runtime_files_with_canary": {k: v for k, v in leaks.items() if v},
        "passed": response.status_code == 200 and bool(appended) and not any(leaks.values())
                  and not any(c in text for c in (TOKEN, PASSWORD)),
        "runtime_dir": str(RUNTIME),
        "passed_non_vacuous": bool(appended),
        "scope": "One real agent request with synthetic canaries; checks files appended under the app runtime dir only.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
