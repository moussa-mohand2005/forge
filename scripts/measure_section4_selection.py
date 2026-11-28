"""Measure the actual model-selected workspace action, without applying any files."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import time

from measure_section4 import ROOT, configure_runtime


async def main(args):
    configure_runtime(args.base_url, args.pid)
    from app import workspace_actions
    from app.observability import trace_run, take_generation_metrics
    from app.schemas import ChatRequest
    from app.experiment_manifest import build_experiment_manifest
    import httpx

    corpus_file = ROOT / 'evaluation/section4/selection-cases.json'
    corpus = json.loads(corpus_file.read_text(encoding='utf-8'))
    args.output.mkdir(parents=True, exist_ok=False)
    original = workspace_actions.ACTION_INSTRUCTION
    with httpx.Client(timeout=10, trust_env=False) as client:
        props = client.get(args.base_url + '/props').raise_for_status().json()
    manifest = build_experiment_manifest(model_path=args.model, server_props=props)
    (args.output / 'provenance.json').write_text(json.dumps({
        'manifest': manifest, 'server_props': props,
        'corpus_sha256': hashlib.sha256(corpus_file.read_bytes()).hexdigest(),
        'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'original_instruction': original, 'candidate_instruction': corpus['candidate_instruction'],
        'execution': 'No proposals applied; actual choose_workspace_action; default prompt caching allowed.'}, indent=2), encoding='utf-8')
    summaries = []
    try:
        for repetition in range(2):
            variants = [('original', original), ('candidate', corpus['candidate_instruction'])]
            for variant, instruction in variants if repetition == 0 else reversed(variants):
                workspace_actions.ACTION_INSTRUCTION = instruction
                for case in corpus['cases']:
                    started = time.perf_counter()
                    record = {'variant': variant, 'repetition': repetition, 'case': case,
                              'status': 'failed', 'actual': None, 'correct': False}
                    with trace_run('diagnostic'):
                        try:
                            decision = await workspace_actions.choose_workspace_action(ChatRequest(message=case['task']))
                            record.update(status='completed', decision=decision, actual=decision['tool'],
                                          correct=decision['tool'] == case['expected'])
                        except Exception as error:
                            record['error'] = {'type': type(error).__name__, 'code': getattr(error, 'code', None),
                                               'message': str(error)[:1000]}
                        record['metrics'] = take_generation_metrics()
                    record['elapsed_ms'] = round((time.perf_counter() - started) * 1000, 3)
                    with (args.output / f"{variant}-{case['id']}-{repetition}.json").open('x', encoding='utf-8') as stream:
                        json.dump(record, stream, indent=2)
                    summary = {k: record[k] for k in ('variant', 'repetition', 'actual', 'correct', 'status', 'elapsed_ms')}
                    summary['case'] = case['id']
                    summaries.append(summary)
                    print(json.dumps(summary), flush=True)
    finally:
        workspace_actions.ACTION_INSTRUCTION = original
        with (args.output / 'summary.json').open('x', encoding='utf-8') as stream:
            json.dump(summaries, stream, indent=2)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='http://127.0.0.1:8084')
    parser.add_argument('--pid', required=True, type=int)
    parser.add_argument('--model', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    asyncio.run(main(parser.parse_args()))
