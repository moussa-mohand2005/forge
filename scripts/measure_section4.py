"""Bounded original-model experiments; saves raw events, including failed cases.

Does not start servers, download models, change defaults or execute generated code.
"""
from __future__ import annotations

import argparse
import ast
import asyncio
from collections import Counter
import hashlib
import ipaddress
import json
import math
import os
import re
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))


def configure_runtime(base_url, pid):
    endpoint = urlsplit(base_url)
    try:
        local = ipaddress.ip_address(endpoint.hostname or '').is_loopback
    except ValueError:
        local = endpoint.hostname == 'localhost'
    if (not local or endpoint.scheme != 'http' or endpoint.username or endpoint.password
            or endpoint.path not in ('', '/') or endpoint.query or endpoint.fragment):
        raise ValueError('Experiment requires an HTTP loopback endpoint')
    if type(pid) is not int or pid <= 0:
        raise ValueError('pid must be positive')
    os.environ['LLAMA_SERVER_URL'] = base_url.rstrip('/')
    os.environ['FORGE_MODEL_SERVER_PID'] = str(pid)


def sequence_quality(text, count=120):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    values = Counter(int(line) for line in lines if line.isdecimal())
    return {'complete': lines == [str(n) for n in range(1, count + 1)],
            'missing': [n for n in range(1, count + 1) if n not in values],
            'repeated': sorted(n for n, occurrences in values.items() if occurrences > 1),
            'line_count': len(lines)}


def context_variants(case):
    prefix = case['question'] + '\n\nProject files:\n'
    relevant = case['relevant_context']
    irrelevant = case['irrelevant_context_unit'] * case['irrelevant_repetitions']
    return prefix + irrelevant + relevant, prefix + relevant


def python_candidate(text):
    code = text
    if text.startswith('```'):
        match = re.fullmatch(r'```(?:python)?\r?\n([\s\S]*)```\s*', text)
        if not match:
            return None
        code = match.group(1)
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, TypeError):
        return None
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef) or tree.body[0].name != 'clamp':
        return None
    return code


def workload_summary(rows, wall_ms):
    counts = [row.get('usage', {}).get('completion_tokens') for row in rows]
    complete = bool(rows) and all(row['status'] == 'completed' and row.get('usage_complete') is True
                   and type(count) is int and count >= 0
                   for row, count in zip(rows, counts))
    known = sum(count for count in counts if type(count) is int and count >= 0)
    return {'wall_ms': wall_ms, 'completed': sum(row['status'] == 'completed' for row in rows),
            'failed': sum(row['status'] != 'completed' for row in rows),
            'known_output_tokens': known,
            'output_tokens_per_second': round(known * 1000 / wall_ms, 4) if complete and wall_ms > 0 else None,
            'scope': 'aggregate workload throughput including prefill/queueing, not decode speed'}


def queue_gauges(text):
    values = {'processing': None, 'deferred': None}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        for name in values:
            if parts[0] == f'llamacpp:requests_{name}':
                try:
                    value = float(parts[1])
                    if math.isfinite(value) and value >= 0:
                        values[name] = value
                except ValueError:
                    pass
    return values


async def measure(client, base_url, message, budget):
    from app.inference import generation_events
    from app.observability import take_generation_metrics
    take_generation_metrics()  # Discard stale metrics from an earlier request in this task.
    payload = {'messages': [{'role': 'system', 'content': 'You are a software-engineering assistant.'},
                            {'role': 'user', 'content': message}],
               'temperature': 0, 'seed': 42, 'max_tokens': budget, 'cache_prompt': False,
               'stream': True, 'stream_options': {'include_usage': True}}
    row = {'request': payload, 'events': [], 'answer': None, 'ttft_ms': None,
           'status': 'failed', 'scope': 'client-received stream; automatic continuation enabled'}
    # A round may mutate the payload; preserve the original experimental input.
    row['request'] = json.loads(json.dumps(payload))
    started = time.perf_counter()
    try:
        async for event in generation_events(client, base_url, payload, 'Qwen2.5-Coder-7B-Instruct'):
            elapsed = round((time.perf_counter() - started) * 1000, 3)
            row['events'].append({'elapsed_ms': elapsed, 'event': event})
            if event['type'] == 'delta' and event.get('content') and row['ttft_ms'] is None:
                row['ttft_ms'] = elapsed
            if event['type'] == 'done':
                row['answer'] = event.get('answer')
                row['usage'] = event.get('usage')
                row['status'] = 'completed'
    except Exception as error:
        row['error'] = {'type': type(error).__name__, 'message': str(error)[:1000]}
    finally:
        row['metrics'] = take_generation_metrics()
        metrics = row['metrics'] or {}
        row['known_usage'] = metrics.get('known_usage', {})
        row['usage_complete'] = metrics.get('usage_complete') is True
        # Public done usage may contain zero substitutions. Only the explicit
        # completeness flag permits treating counts as full accounting.
        row['usage'] = row['known_usage']
    row['elapsed_ms'] = round((time.perf_counter() - started) * 1000, 3)
    row['continuations'] = sum(item['event']['type'] == 'continuation' for item in row['events'])
    return row


async def main(args):
    configure_runtime(args.base_url, args.pid)
    import httpx
    from app.resource_metrics import ResourceMonitor
    from app.experiment_manifest import build_experiment_manifest
    corpus_path = ROOT / 'evaluation/section4/cases.json'
    corpus = json.loads(corpus_path.read_text(encoding='utf-8'))
    args.output.mkdir(parents=True, exist_ok=False)
    async with httpx.AsyncClient(timeout=300, trust_env=False) as client:
        props_response = await client.get(args.base_url + '/props')
        props_response.raise_for_status()
        props = props_response.json()
        manifest = build_experiment_manifest(model_path=args.model, server_props=props)
        (args.output / 'provenance.json').write_text(json.dumps({
            'manifest': manifest, 'server_props': props, 'pid': args.pid,
            'corpus_sha256': hashlib.sha256(corpus_path.read_bytes()).hexdigest(),
            'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'note': 'Warm server; per-request prompt cache disabled; no training.'}, indent=2), encoding='utf-8')
        if args.mode == 'load':
            await measure_load(args, client)
            return
        if args.mode == 'queue':
            await measure_queue(args, client)
            return
        if args.mode == 'long':
            case = next(c for c in corpus['cases'] if c['id'] == 'long-sequence')
            jobs = [('long', case['message'], case['per_round_tokens'])]
        elif args.mode == 'context':
            case = next(c for c in corpus['cases'] if c['id'] == 'context-dependency')
            full, reduced = context_variants(case)
            jobs = [('full', full, 32), ('reduced', reduced, 32)]
        else:
            jobs = [(c['id'] + '-' + variant, c[variant], 256)
                    for c in corpus['cases'] if 'standard' in c
                    for variant in ('standard', 'optimized')]
        summaries = []
        for repetition in range(args.repetitions):
            # Alternate order to expose, not eliminate, order/cache/thermal effects.
            ordered = jobs if repetition % 2 == 0 else list(reversed(jobs))
            for name, message, budget in ordered:
                monitor = ResourceMonitor(pid=args.pid)
                monitor.start()
                try:
                    row = await measure(client, args.base_url, message, budget)
                finally:
                    resources = monitor.stop()
                row['resources'] = resources
                row['repetition'] = repetition
                row['case'] = name
                if args.mode == 'long':
                    row['quality'] = sequence_quality(row['answer'] or '')
                elif args.mode == 'context':
                    row['quality'] = {'complete': (row['answer'] or '').strip() == case['expected']}
                else:
                    row['quality'] = {'complete': None, 'reason': 'needs functional/manual review; generated code not executed'}
                with (args.output / f'{name}-{repetition}.json').open('x', encoding='utf-8') as stream:
                    json.dump(row, stream, indent=2)
                summaries.append({k: row[k] for k in ('case', 'repetition', 'status', 'ttft_ms',
                                                     'elapsed_ms', 'continuations', 'quality')})
                print(json.dumps(summaries[-1]), flush=True)
        with (args.output / 'summary.json').open('x', encoding='utf-8') as stream:
            json.dump(summaries, stream, indent=2)


async def measure_load(args, client):
    from app.resource_metrics import ResourceMonitor
    messages = [
        'In one short sentence explain what Python len returns. No code.',
        'In one short sentence explain what Python sorted returns. No code.',
    ]
    summaries = []
    for repetition in range(args.repetitions):
        for parallel in ([1, 2] if repetition % 2 == 0 else [2, 1]):
            monitor = ResourceMonitor(pid=args.pid)
            monitor.start()
            started = time.perf_counter()
            try:
                if parallel == 1:
                    rows = [await measure(client, args.base_url, message, 64) for message in messages]
                else:
                    rows = await asyncio.gather(*(measure(client, args.base_url, message, 64) for message in messages))
            finally:
                resources = monitor.stop()
            summary = workload_summary(rows, round((time.perf_counter() - started) * 1000, 3))
            summary.update(parallel=parallel, repetition=repetition)
            with (args.output / f'parallel-{parallel}-{repetition}.json').open('x', encoding='utf-8') as stream:
                json.dump({'summary': summary, 'rows': rows, 'resources': resources}, stream, indent=2)
            summaries.append(summary)
            print(json.dumps(summary), flush=True)
    # Rejection is measured separately, never mixed into successful throughput.
    oversized = await measure(client, args.base_url, 'Explain this:\n' + 'return value\n' * 5000, 64)
    with (args.output / 'oversized-rejection.json').open('x', encoding='utf-8') as stream:
        json.dump(oversized, stream, indent=2)
    with (args.output / 'summary.json').open('x', encoding='utf-8') as stream:
        json.dump(summaries, stream, indent=2)


async def measure_queue(args, client):
    from app.resource_metrics import ResourceMonitor
    monitor = ResourceMonitor(pid=args.pid)
    monitor.start()
    started = time.perf_counter()
    tasks = [asyncio.create_task(measure(client, args.base_url, message, 64)) for message in (
        'In one short sentence explain Python lists.',
        'In one short sentence explain Python tuples.',
        'In one short sentence explain Python dictionaries.',
    )]
    samples = []
    try:
        while not all(task.done() for task in tasks):
            try:
                response = await client.get(args.base_url + '/metrics', timeout=5)
                response.raise_for_status()
                sample = queue_gauges(response.text)
            except Exception as error:
                sample = {'processing': None, 'deferred': None, 'error': type(error).__name__}
            samples.append({'elapsed_ms': round((time.perf_counter()-started)*1000, 3), **sample})
            await asyncio.sleep(0.25)
        rows = await asyncio.gather(*tasks)
    finally:
        resources = monitor.stop()
    summary = workload_summary(rows, round((time.perf_counter()-started)*1000, 3))
    summary['queue_observed'] = any(sample.get('deferred') is not None and sample['deferred'] > 0 for sample in samples)
    with (args.output / 'queue.json').open('x', encoding='utf-8') as stream:
        json.dump({'summary': summary, 'rows': rows, 'samples': samples, 'resources': resources}, stream, indent=2)
    print(json.dumps(summary), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=['long', 'context', 'prompt', 'load', 'queue'], required=True)
    parser.add_argument('--base-url', default='http://127.0.0.1:8084')
    parser.add_argument('--model', type=Path, required=True)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--repetitions', type=int, default=2, choices=range(1, 5))
    asyncio.run(main(parser.parse_args()))
