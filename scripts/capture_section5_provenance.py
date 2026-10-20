"""Bind the section-5 evidence to the trusted local model/process and tools."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.experiment_manifest import build_experiment_manifest  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', required=True, type=Path)
    parser.add_argument('--pid', required=True, type=int)
    args = parser.parse_args()
    os.environ['FORGE_MODEL_SERVER_PID'] = str(args.pid)
    study = ROOT / 'docs/section5-20261020/study'
    request = json.loads((study / 'py-json-eval/request.json').read_text(encoding='utf-8'))
    with httpx.Client(base_url='http://127.0.0.1:8080', timeout=10) as client:
        props = client.get('/props').raise_for_status().json()
    report = build_experiment_manifest(model_path=args.model, prompt=request['messages'][0]['content'],
                                       inference_settings=request, server_props=props)
    report['corpus_sha256'] = hashlib.sha256((ROOT / 'evaluation/section5/cases.json').read_bytes()).hexdigest()
    report['evaluation_script_sha256'] = hashlib.sha256((ROOT / 'scripts/evaluate_section5_quality.py').read_bytes()).hexdigest()
    report['image_inspect'] = json.loads(subprocess.run(
        ['docker', 'image', 'inspect', 'forge-sandbox-python:latest', 'forge-sandbox-node:latest'],
        capture_output=True, text=True, check=True, timeout=20).stdout)
    report['training_executed'] = False
    output = study / 'provenance.json'
    with output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
    print(json.dumps({'path': str(output), 'model': report['model'], 'runtime_binding': report['runtime']['connection_status']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
