"""Offline completion audit: recompute scores and verify source/output bindings."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from evaluate_section5_quality import OUT, RULES, SCHEMA, aggregate, digest, tool_issues  # noqa: E402
from app.quality import QualityScanResult  # noqa: E402
from app.quality_evaluation import completed_tests, score_findings, tool_measurements_available  # noqa: E402


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    cases = read(ROOT / 'evaluation/section5/cases.json')
    report = read(OUT / 'comparison-report-v2.json')
    manifest = read(OUT / 'manifest.json')
    provenance = read(OUT / 'provenance.json')
    corpus_hash = hashlib.sha256((ROOT / 'evaluation/section5/cases.json').read_bytes()).hexdigest()
    require(report['complete'] and len(report['cases']) == len(cases) == 12, 'Missing cases')
    require(corpus_hash == report['corpus_sha256'] == manifest['corpus_sha256'] == provenance['corpus_sha256'], 'Corpus hash mismatch')
    require(provenance['runtime']['connection_status'] == 'matched_local_process', 'Unbound model provenance')
    require(bool(provenance['model']['sha256']), 'Missing actual model hash')
    runtime_model = manifest['models']['data'][0]['id']
    model_path = Path(runtime_model)
    require(model_path.is_file() and model_path.stat().st_size == provenance['model']['size_bytes'], 'Model artifact missing/changed')
    current_images = json.loads(subprocess.run(
        ['docker', 'image', 'inspect', 'forge-sandbox-python:latest', 'forge-sandbox-node:latest'],
        capture_output=True, text=True, timeout=20, check=True).stdout)
    require([image['Id'] for image in current_images] == [image['Id'] for image in provenance['image_inspect']], 'Image identity changed')
    rows = {row['id']: row for row in report['cases']}
    verified_executions = 0
    rule_only = []
    for case in cases:
        folder = OUT / case['id']
        row = rows[case['id']]
        require(digest(case['source']) == row['source_sha256'], 'Source hash mismatch')
        request = read(folder / 'request.json')
        supplied = json.loads(request['messages'][1]['content'])
        require(set(supplied) == {'source', 'language', 'contract'}, 'Gold labels or tests leaked into request')
        require(supplied == {key: case[key] for key in ('source', 'language', 'contract')}, 'Wrong prompt source')
        require(json.loads(request['messages'][0]['content'].split('Selected rules: ')[1]) == RULES, 'Different rubric')
        prediction = read(folder / 'model-response.json')
        require(digest(json.dumps(request, sort_keys=True)) == prediction['binding'], 'Request binding mismatch')
        require(prediction['status'] == 'completed', 'Missing actual successful model response')
        raw = prediction['raw']
        choice = raw['choices'][0]
        require(raw['model'] == runtime_model and choice['finish_reason'] == 'stop', 'Wrong model or truncated output')
        require(json.loads(choice['message']['content']) == prediction['parsed'], 'Parsed output differs from raw response')
        jsonschema.validate(prediction['parsed'], SCHEMA)
        require(score_findings(case['expected'], prediction['parsed']['issues']) == row['model'], 'Wrong model score')
        scan = QualityScanResult.model_validate(read(folder / 'tool-result-v2.json'))
        require(tool_measurements_available(scan.metrics['files']), 'Unavailable tool measurement')
        require(score_findings(case['expected'], tool_issues(scan)) == row['tools'], 'Wrong tool score')
        require((folder / 'static' / case['file']).read_text(encoding='utf-8') == case['source'], 'Scanned source changed')
        parent = case.get('control_for')
        if case.get('security') or parent:
            variants = ['original', 'model'] + (['reference'] if case.get('reference') else [])
            for variant in variants:
                evidence = read(folder / f'{variant}-execution-v2.json')
                variant_folder = folder / f'{variant}-v2'
                source = (variant_folder / case['file']).read_text(encoding='utf-8')
                tests = (variant_folder / ('test_security.py' if case['language'] == 'python' else 'security.test.ts')).read_text(encoding='utf-8')
                require(evidence['binding'] == digest(source + '\0' + tests), 'Executed source/test binding mismatch')
                target = prediction['parsed']['fixed_source'] if variant == 'model' else case['reference'] if variant == 'reference' else case['source']
                require(source == target, 'Model/reference source edited before execution')
                passed = completed_tests(evidence['execution'], evidence['expected_tests']) and (evidence['typecheck'] is None or evidence['typecheck']['status'] == 'completed')
                require(evidence['passed'] == passed, 'Invalid patch approval')
                if variant == 'reference' or (variant == 'original' and parent):
                    require(passed, 'Broken reference/negative control')
                if variant == 'original' and case.get('security'):
                    require(not passed and evidence['execution']['test_summary'].get('failed', 0) > 0, 'Vulnerability not exhibited')
                    require('AssertionError' in evidence['execution']['stdout'] + evidence['execution']['stderr'], 'Vulnerable case failed for non-assertion reason')
                if variant == 'model':
                    require(row['model_patch_passed'] == passed, 'Patch score mismatch')
                verified_executions += 1
        # Post-hoc diagnostic ONLY: collapse line information, keep primary score.
        gold = [{'rule_id': rule, 'line': 1} for rule in sorted({item['rule_id'] for item in case['expected']})]
        actual = [{'rule_id': rule, 'line': 1} for rule in sorted({item['rule_id'] for item in prediction['parsed']['issues']})]
        rule_only.append({'diagnostic': score_findings(gold, actual)})
    require(aggregate(report['cases'], 'tools') == report['tools'], 'Aggregate tools score mismatch')
    require(aggregate(report['cases'], 'model') == report['model'], 'Aggregate model score mismatch')
    require(read(OUT / 'approval-gates.json')['passed'], 'Approval protocol negative checks failed')
    result = {
        'passed': True, 'cases': len(cases), 'bound_container_executions': verified_executions,
        'model_generations': 12, 'unchanged_raw_responses_verified': True,
        'primary_matching': 'exact rule and source line (predeclared)',
        'rule_only_posthoc_diagnostic': aggregate(rule_only, 'diagnostic'),
        'scope': 'Verification completion is not a claim that every model prediction or patch is correct',
        'protocol_files_sha256': {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in (
            'scripts/evaluate_section5_quality.py', 'scripts/audit_section5_evidence.py',
            'evaluation/section5/path_boundary_probe.py', 'backend/app/quality_evaluation.py', 'backend/app/typescript_quality.cjs')},
    }
    (OUT / 'completion-audit.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
