"""Verify every prepared record and build a portable token-gate manifest.

Token counts here are the freshly computed preparation counts. This checks
their complete coverage/bounds, ZIP CRCs, schema and split separation. It does
not claim semantic quality, near-duplicate safety or licensing approval.
"""
import argparse
import hashlib
import json
import zipfile
from collections import Counter
from pathlib import Path


SPLITS = ('train', 'validation', 'test')


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def verify_bundle(candidate_path: Path, output_dir: Path, *, max_tokens=2048) -> dict:
    candidate = json.loads(candidate_path.read_text(encoding='utf-8'))
    if max_tokens <= 0 or not candidate.get('datasets'):
        raise ValueError('A positive token budget and candidate datasets are required')
    policy = dict(candidate.get('training_policy', {}))
    policy.update(max_tokens=max_tokens, over_budget='drop')
    manifest = {'version': 1, 'status': 'token_budget_verified',
                'scope': 'Structural/token verification only; semantic and cross-source review remain open.',
                'training_policy': policy, 'candidate_manifest_sha256': sha256_file(candidate_path),
                'datasets': {}, 'build_stats': {}}
    for name, original in candidate['datasets'].items():
        if '/' in name or '\\' in name or ':' in name or name in ('.', '..'):
            raise ValueError('Unsafe dataset name')
        path = output_dir / f'{name}-training-ready.zip'
        counts = Counter({split: 0 for split in SPLITS})
        maximum, minimum, total = 0, None, 0
        ids, inputs = set(), {}
        with zipfile.ZipFile(path) as archive:
            if sorted(archive.namelist()) != sorted(f'{split}.jsonl' for split in SPLITS):
                raise ValueError(f'{name}: unexpected or missing ZIP members')
            for split in SPLITS:
                with archive.open(f'{split}.jsonl') as stream:
                    for raw in stream:
                        if not raw.strip():
                            continue
                        row = json.loads(raw)
                        value = row.get('token_count')
                        if (type(value) is not int or not 0 <= value <= max_tokens
                                or row.get('split') != split or row.get('prepared_for_training') is not True):
                            raise ValueError(f'{name}: unprepared, wrong split or over-budget record')
                        record_id, messages = row.get('record_id'), row.get('messages')
                        if not isinstance(record_id, str) or not record_id or record_id in ids:
                            raise ValueError(f'{name}: missing or duplicate record ID')
                        if (not isinstance(messages, list) or len(messages) < 3
                                or not all(isinstance(item, dict) for item in messages)
                                or [item.get('role') for item in messages[:3]] != ['system', 'user', 'assistant']
                                or not all(isinstance(item.get('content'), str) and item['content'].strip() for item in messages)):
                            raise ValueError(f'{name}: invalid conversation')
                        key = hashlib.sha256(messages[1]['content'].encode('utf-8')).hexdigest()
                        if key in inputs and inputs[key] != split:
                            raise ValueError(f'{name}: input leakage between splits')
                        inputs[key] = split
                        ids.add(record_id)
                        counts[split] += 1
                        maximum, minimum = max(maximum, value), value if minimum is None else min(minimum, value)
                        total += value
        accepted = sum(counts.values())
        if not accepted:
            raise ValueError(f'{name}: no retained records')
        details = dict(original)
        details.update(sources=[path.name], records=accepted, splits=dict(counts), single_split_records=0,
                       token_count={'measured_records': accepted, 'missing_records': 0,
                                    'minimum': minimum, 'maximum': maximum,
                                    'average': round(total / accepted, 2), 'over_2048': 0,
                                    'tokenizer': 'Local Qwen chat template; fresh per-record recount during preparation'})
        # Historical candidate audit statistics must not masquerade as a new
        # full semantic/duplicate audit of the filtered data.
        details.pop('quality', None)
        manifest['datasets'][name] = details
        manifest['build_stats'][name] = {'archive': path.name, 'sha256': sha256_file(path),
                                        'accepted': accepted, 'splits': dict(counts)}
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate_manifest', type=Path)
    parser.add_argument('output_dir', type=Path)
    parser.add_argument('--max-tokens', type=int, default=2048)
    args = parser.parse_args()
    output = args.output_dir / 'manifest.json'
    if output.exists():
        raise FileExistsError(f'Refusing to overwrite {output}')
    result = verify_bundle(args.candidate_manifest, args.output_dir, max_tokens=args.max_tokens)
    with output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(json.dumps({'verified': True, 'manifest': str(output),
                      'datasets': {name: data['records'] for name, data in result['datasets'].items()}}))


if __name__ == '__main__':
    main()
