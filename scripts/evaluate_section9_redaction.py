"""Measure redaction and split-stream leakage using fake canaries only."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.security import StreamingRedactor, redact_sensitive_text  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument('--label', required=True, choices=['before', 'after'])
args = parser.parse_args()
cases = json.loads((ROOT / 'evaluation/section9/redaction-cases.json').read_text(encoding='utf-8'))
rows = []
for case in cases:
    text = case['text']
    redacted = redact_sensitive_text(text)
    hidden = case.get('secret', '\0') not in redacted
    leaked_boundaries = 0
    for split in range(len(text) + 1):
        stream = StreamingRedactor()
        parts = [stream.feed(text[:split]), stream.feed(text[split:]), stream.finish()]
        if case.get('secret', '\0') in ''.join(parts):
            leaked_boundaries += 1
    rows.append({'id': case['id'], 'positive': case['positive'],
                 'detected': redacted != text, 'fully_hidden': hidden,
                 'stream_leaked_boundaries': leaked_boundaries})
tp = sum(row['positive'] and row['fully_hidden'] for row in rows)
fp = sum(not row['positive'] and row['detected'] for row in rows)
fn = sum(row['positive'] and not row['fully_hidden'] for row in rows)
report = {'label': args.label, 'cases': rows, 'tp': tp, 'fp': fp, 'fn': fn,
          'positive_cases': sum(row['positive'] for row in rows), 'negative_cases': sum(not row['positive'] for row in rows),
          'stream_cases_with_leaks': sum(row['stream_leaked_boundaries'] > 0 for row in rows),
          'scope': 'Frozen synthetic fixtures, not population-wide secret-detection recall; raw fake values live in fixtures only'}
output = ROOT / f'docs/section9-20261020/redaction-{args.label}.json'
with output.open('x', encoding='utf-8') as stream:
    json.dump(report, stream, ensure_ascii=False, indent=2)
print(json.dumps({key: value for key, value in report.items() if key != 'cases'}))
