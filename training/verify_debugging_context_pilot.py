"""Independently verify local pilot contents; never execute repository code."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

import pyarrow.parquet as pq

from training.training_format import format_example, load_pinned_tokenizer


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    output = args.output.resolve()
    report = json.loads((output / 'report.json').read_text(encoding='utf-8'))
    original = root / 'datasets/training-overlap-screened-20261013/debugging-training-ready.zip'
    assert digest(original.read_bytes()) == report['source_archive_sha256']
    parquet = root / 'training/real-data/raw/swe-gym/train-00000-of-00001.parquet'
    assert digest(parquet.read_bytes()) == report['raw_parquet_sha256']
    sources = {r['instance_id']: r for r in pq.read_table(
        parquet, columns=['instance_id', 'repo', 'base_commit', 'patch']).to_pylist()}
    tokenizer = load_pinned_tokenizer(root / 'training/tokenizers/Qwen2.5-Coder-7B-Instruct',
                                      report['tokenizer_hashes'])
    all_ids, repositories, counts, maximum, restored = set(), {}, {}, {}, 0
    with zipfile.ZipFile(original) as old, zipfile.ZipFile(output / 'forge-debugging-context-pilot.zip') as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == {'train.jsonl', 'validation.jsonl', 'report.json'}
        assert archive.read('report.json') == (output / 'report.json').read_bytes()
        for split in ('train', 'validation'):
            raw = (output / (split + '.jsonl')).read_bytes()
            assert raw == archive.read(split + '.jsonl')
            assert digest(raw) == report['split_hashes'][split]
            lineage = {r['record_id']: r for r in map(json.loads, old.read(split + '.jsonl').splitlines())}
            rows = [json.loads(line) for line in raw.splitlines()]
            repositories[split], maximum[split] = set(), 0
            for row in rows:
                identifier = row['record_id']
                assert identifier not in all_ids and identifier in lineage
                all_ids.add(identifier)
                assert row['split'] == split
                meta = row['metadata']
                source = sources[meta['instance_id']]
                assert meta['repository'] == source['repo'] and meta['base_commit'] == source['base_commit']
                repositories[split].add(meta['repository'].casefold())
                patch = row['messages'][2]['content']
                assert patch == source['patch']
                assert lineage[identifier]['messages'][2]['content'] == patch.strip()
                assert digest(patch.encode()) == meta['source_patch_sha256']
                restored += int(meta['source_patch_whitespace_restored'])
                encoded = format_example(row, tokenizer, max_tokens=2048)
                maximum[split] = max(maximum[split], len(encoded['input_ids']))
                context = meta['source_context']
                assert context['selection'] == 'oracle_changed_file_old_hunks'
                assert context['tests_executed'] is False and context['semantic_correctness_verified'] is False
                with tempfile.TemporaryDirectory(prefix='forge-independent-patch-') as tmp:
                    for file in context['files']:
                        relative = Path(file['path'])
                        assert not relative.is_absolute() and '..' not in relative.parts
                        destination = Path(tmp) / relative
                        if not file['exists_at_base']:
                            continue
                        cached = root / 'datasets/debugging-context-source-cache-20261015' / meta['repository'] / meta['base_commit'] / relative
                        data = cached.read_bytes()
                        assert digest(data) == file['sha256']
                        lines = data.decode('utf-8').splitlines()
                        for lo, hi in file['ranges']:
                            excerpt = '\n'.join(lines[lo - 1:hi])
                            expected = f"FILE: {file['path']} — original lines {lo}-{hi}\n```\n{excerpt}\n```"
                            assert expected in row['messages'][1]['content']
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        destination.write_bytes(data)
                    check = subprocess.run(['git', 'apply', '--check', '--whitespace=nowarn', '-'],
                        input=(patch.rstrip('\n') + '\n').encode(), cwd=tmp, capture_output=True, timeout=20)
                    assert check.returncode == 0, check.stderr
            counts[split] = len(rows)
    assert not repositories['train'] & repositories['validation']
    assert counts == report['counts'] == report['target_counts']
    assert report['test_read'] is False and report['training_executed'] is False
    result = {'counts': counts, 'max_tokens': maximum, 'patch_checks_passed': sum(counts.values()),
              'original_patch_whitespace_restored': restored, 'zip_sha256': digest(
                  (output / 'forge-debugging-context-pilot.zip').read_bytes()),
              'original_archive_unchanged': True, 'test_read': False,
              'functional_tests_executed': False, 'training_executed': False}
    (output / 'verification.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
