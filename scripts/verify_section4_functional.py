"""Run saved generated clamp functions only in the existing Docker sandbox."""
import argparse
import hashlib
import json
from pathlib import Path

from measure_section4 import ROOT, python_candidate


def main(args):
    from app.docker_sandbox import DockerSandboxRequest, docker_policy, run_docker_sandbox
    from app.quality_evaluation import completed_tests
    tests = (ROOT / 'evaluation/section4/clamp_checks.py').read_text(encoding='utf-8')
    args.output.mkdir(parents=True, exist_ok=False)
    results = []
    sources = [(path.stem, json.loads(path.read_text(encoding='utf-8'))['answer'])
               for path in sorted(args.inputs.glob('python-boundary-*.json'))]
    sources += [
        ('reference', 'def clamp(value, low, high):\n    if low > high:\n        raise ValueError()\n    return max(low, min(value, high))\n'),
        ('negative-control', 'def clamp(value, low, high):\n    return value\n'),
    ]
    for name, answer in sources:
        code = python_candidate(answer or '')
        row = {'case': name, 'format_valid': code is not None, 'execution': None, 'passed': False}
        if code is not None:
            folder = args.output / name
            folder.mkdir()
            # Materialized experimental artifacts, never imported or executed by the host.
            (folder / 'subject.py').write_text(code, encoding='utf-8')
            (folder / 'clamp_checks.py').write_text(tests, encoding='utf-8')
            row['binding'] = hashlib.sha256((code + '\0' + tests).encode()).hexdigest()
            request = DockerSandboxRequest(
                workspace_path=str(folder.resolve().relative_to(ROOT)), approved=True,
                command=['pytest', '-q', 'clamp_checks.py'], memory_mb=256, timeout_seconds=40)
            result = run_docker_sandbox(request).model_dump()
            row['execution'] = result
            row['passed'] = completed_tests(result, 14) and result.get('exit_code') == 0
        results.append(row)
        with (args.output / f'{name}-execution.json').open('x', encoding='utf-8') as stream:
            json.dump(row, stream, indent=2)
        print(json.dumps({'case': name, 'format_valid': row['format_valid'], 'passed': row['passed']}), flush=True)
    with (args.output / 'report.json').open('x', encoding='utf-8') as stream:
        json.dump({'expected_checks_per_candidate': 14, 'docker_policy': docker_policy(),
                   'sources': results, 'host_generated_code_execution': False}, stream, indent=2)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    main(parser.parse_args())
