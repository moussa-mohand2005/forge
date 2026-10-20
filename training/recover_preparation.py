"""Recover trusted sequential preparer output, then recount uncommitted tails.

Only explicitly identified outputs from the same tokenizer/budget run qualify.
An output's last newline-committed row bounds its processed source prefix.
Unterminated tails are ignored; source contents/order are checked before reuse.
This is not an importer for arbitrary externally supplied cached token counts.
"""
import argparse
import json
import os
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

from training.prepare_training_archives import SPLITS, _iter_rows, _validate_split


def recover_archive(source, output, recovery_files, *, token_counter=None,
                    batch_counter=None, max_tokens=2048):
    if output.exists():
        raise FileExistsError(output)
    if max_tokens <= 0 or (token_counter is None and batch_counter is None):
        raise ValueError('Positive budget and explicit tokenizer required')
    recovered = {s: [] for s in SPLITS}
    all_ids = set()
    for path in recovery_files:
        with path.open('rb') as stream:
            for raw in stream:
                if not raw.endswith(b'\n'):
                    break
                row = json.loads(raw)
                split = _validate_split(row)
                value, rid = row.get('token_count'), row.get('record_id')
                if (type(value) is not int or not 0 <= value <= max_tokens
                        or row.get('prepared_for_training') is not True
                        or not isinstance(rid, str) or not rid or rid in all_ids):
                    raise ValueError('Invalid recovery record')
                all_ids.add(rid)
                recovered[split].append(row)
    positions = Counter()
    stats = {'source': str(source), 'output': str(output), 'max_tokens': max_tokens,
             'processed': 0, 'accepted': 0, 'recovered_records': 0}
    rejected = Counter()
    pending = []
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='recovery-', dir=output.parent) as work:
        work = Path(work)
        handles = {s: (work / f'{s}.jsonl').open('w', encoding='utf-8') for s in SPLITS}
        def write(row, value):
            handles[row['split']].write(json.dumps(dict(row, token_count=value, prepared_for_training=True), ensure_ascii=False)+'\n')
            stats['accepted'] += 1
        def flush():
            if not pending:
                return
            conversations = [r['messages'] for r in pending]
            values = (batch_counter(conversations) if batch_counter is not None
                      else [token_counter(m) for m in conversations])
            if len(values) != len(pending):
                raise ValueError('Wrong batch size from tokenizer')
            for row, value in zip(pending, values):
                if type(value) is not int or value < 0:
                    raise ValueError('Invalid tokenizer result')
                if value > max_tokens:
                    rejected['token_budget_exceeded'] += 1
                else:
                    write(row, value)
            pending.clear()
        try:
            for row in _iter_rows(source):
                stats['processed'] += 1
                split = _validate_split(row)
                index = positions[split]
                if index < len(recovered[split]):
                    cached = recovered[split][index]
                    if row.get('record_id') == cached['record_id']:
                        clean = lambda r: {k: v for k, v in r.items() if k not in ('token_count', 'prepared_for_training')}
                        if clean(row) != clean(cached):
                            raise ValueError('Recovery content differs from source')
                        write(row, cached['token_count'])
                        positions[split] += 1
                        stats['recovered_records'] += 1
                    elif row.get('record_id') in all_ids:
                        raise ValueError('Recovery rows are out of source order')
                    else:
                        rejected['token_budget_exceeded'] += 1
                else:
                    pending.append(row)
                    if len(pending) >= 32:
                        flush()
            if any(positions[s] != len(recovered[s]) for s in SPLITS):
                raise ValueError('Recovery rows missing from source')
            flush()
        finally:
            for handle in handles.values():
                handle.close()
        temporary = work / 'result.zip'
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for split in SPLITS:
                archive.write(work / f'{split}.jsonl', f'{split}.jsonl')
        if output.exists():
            raise FileExistsError(output)
        os.rename(temporary, output)
    stats['rejected'] = dict(rejected)
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--recovery-file', type=Path, action='append', required=True)
    parser.add_argument('--tokenizer', type=Path, required=True)
    args = parser.parse_args()
    for target in (args.output, args.output.with_suffix('.stats.json')):
        if target.exists():
            raise FileExistsError(f'Refusing to overwrite {target}')
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(str(args.tokenizer), local_files_only=True)
    fresh = 0
    def count(conversations):
        nonlocal fresh
        values = tokenizer.apply_chat_template(conversations, tokenize=True, add_generation_prompt=False)
        fresh += len(values)
        if fresh % 1024 == 0:
            print(json.dumps({'event': 'progress', 'fresh_recounted': fresh}), flush=True)
        return [len(v) for v in values]
    result = recover_archive(args.source, args.output, args.recovery_file, batch_counter=count)
    with args.output.with_suffix('.stats.json').open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps({'event': 'complete', **result}), flush=True)


if __name__ == '__main__':
    main()
