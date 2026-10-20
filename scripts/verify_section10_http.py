"""Live API emission/task correlation probe; not browser latency or training."""
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
os.environ['FORGE_WORKSPACE_ROOT'] = str(ROOT)
sys.path.insert(0, str(ROOT / 'backend'))
from fastapi.testclient import TestClient
from app.main import app
from app.observability import read_task_reports


def main():
    client = TestClient(app)
    response = client.post('/api/chat/stream', json={'message': 'Reply with only READY.'})
    response.raise_for_status()
    events = [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith('data:')]
    assert events[-1]['type'] == 'done', [event['type'] for event in events]
    trace_id = response.headers['X-Forge-Request-ID']
    tasks = [row for row in read_task_reports()['tasks'] if row['trace_id'] == trace_id]
    records = [json.loads(line) for line in (ROOT / 'backend/runtime/telemetry/inference.jsonl').read_text(encoding='utf-8').splitlines()]
    inference = next(row for row in reversed(records) if row.get('trace_id') == trace_id)
    assert len(tasks) == 1 and tasks[0]['status'] == 'completed'
    assert inference['timing']['visible_ttft_ms'] is not None
    assert inference['manifest_id'] in tasks[0]['manifest_ids']
    report = {'scope': 'Live original model via ASGI API; API emission TTFT, not browser/network receipt.',
              'training_executed': False, 'event_types': [event['type'] for event in events],
              'inference': inference, 'task': tasks[0]}
    output = ROOT / 'docs/section10-http-runtime-2026-10-16.json'
    output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(output)


if __name__ == '__main__': main()
