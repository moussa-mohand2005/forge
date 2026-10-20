"""Freeze manifest-bound held-out inputs; never run inference or score targets.

Only Test JSONL payloads are read. Archive hashes bind the other splits, but
their row schemas, counts, leakage and semantic quality are NOT audited here.
The artifact is a preparatory candidate, not an executed baseline or ground
truth. All source flags and full conversations survive in each sample's row.
"""
from __future__ import annotations

import argparse
import hashlib
import heapq
import json
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path


DATASETS = frozenset({
    'code-analysis', 'code-review-code-refinement',
    'code-review-comment-generation', 'code-review-diff-quality',
    'debugging', 'devops', 'documentation', 'test-generation',
})
SPLITS = ('train', 'validation', 'test')


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate JSON key: {key}')
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError(f'Invalid JSON constant: {value}')


def _load(raw):
    try:
        return json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError('Invalid UTF-8 JSON') from error


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _counts(value, name):
    if (not isinstance(value, dict) or set(value) != set(SPLITS)
            or any(type(count) is not int or count < 0 for count in value.values())):
        raise ValueError(f'{name}: invalid split counts')
    return value


def _sources(manifest: dict, root: Path) -> dict:
    if (not isinstance(manifest, dict) or not isinstance(manifest.get('datasets'), dict)
            or set(manifest['datasets']) != DATASETS
            or not isinstance(manifest.get('build_stats'), dict)
            or set(manifest['build_stats']) != DATASETS):
        raise ValueError('Manifest must bind exactly all eight datasets and build_stats')
    sources = {}
    for name in sorted(DATASETS):
        details, build = manifest['datasets'][name], manifest['build_stats'][name]
        if not isinstance(details, dict) or not isinstance(build, dict):
            raise ValueError(f'{name}: invalid manifest entry')
        archive, expected = build.get('archive'), build.get('sha256')
        # Prepared bundle paths are portable filenames relative to the manifest.
        if (not isinstance(archive, str) or not archive or '/' in archive or '\\' in archive
                or ':' in archive or Path(archive).suffix.lower() != '.zip'):
            raise ValueError(f'{name}: archive must be a relative ZIP filename')
        if details.get('sources') != [archive]:
            raise ValueError(f'{name}: sources disagree with build archive')
        if not isinstance(expected, str) or re.fullmatch('[0-9a-f]{64}', expected) is None:
            raise ValueError(f'{name}: missing or invalid archive SHA256')
        counts = _counts(details.get('splits'), name)
        if _counts(build.get('splits'), name) != counts:
            raise ValueError(f'{name}: inconsistent split counts')
        total = sum(counts.values())
        if (type(details.get('records')) is not int or details['records'] != total
                or type(build.get('accepted')) is not int or build['accepted'] != total):
            raise ValueError(f'{name}: inconsistent total counts')
        path = root / archive
        if path.is_symlink() or not path.is_file() or path.resolve().parent != root:
            raise ValueError(f'{name}: archive missing or outside manifest directory')
        if path in [source['path'] for source in sources.values()]:
            raise ValueError(f'{name}: archive reused by multiple datasets')
        if _sha256(path) != expected:
            raise ValueError(f'{name}: archive SHA256 mismatch')
        sources[name] = {'path': path, 'archive': archive, 'sha256': expected,
                         'counts': counts, 'details': details}
    return sources


def _validate_row(row, name, seen):
    if not isinstance(row, dict):
        raise ValueError(f'{name}: Test row must be an object')
    rid = row.get('record_id')
    if not isinstance(rid, str) or not rid.strip() or rid in seen:
        raise ValueError(f'{name}: missing or duplicate Test record ID')
    if row.get('split') != 'test':
        raise ValueError(f'{name}: Test row split mismatch')
    messages = row.get('messages')
    if (not isinstance(messages, list) or len(messages) < 3
            or not all(isinstance(m, dict) and m.get('role') in ('system', 'user', 'assistant', 'tool')
                       and isinstance(m.get('content'), str) and m['content'].strip() for m in messages)
            or [m['role'] for m in messages[:3]] != ['system', 'user', 'assistant']):
        raise ValueError(f'{name}: invalid Test conversation')
    if any(m['role']=='tool' or 'tool_calls' in m or 'function_call' in m for m in messages):
        raise ValueError(f'{name}: tool conversations require a separate evaluation protocol')
    if 'metadata' in row and not isinstance(row['metadata'], dict):
        raise ValueError(f'{name}: invalid Test metadata')
    if type(row.get('token_count')) is not int or row['token_count'] < 0:
        raise ValueError(f'{name}: invalid Test token_count')
    seen.add(rid)


def _select(source, name, per_dataset, seed):
    # A max-heap retains only k complete rows, never k rows per specialist agent.
    # Record identities are retained separately to reject duplicate Test IDs.
    heap, seen = [], set()
    count = 0
    with zipfile.ZipFile(source['path']) as archive:
        if sorted(archive.namelist()) != sorted(s + '.jsonl' for s in SPLITS):
            raise ValueError(f'{name}: ZIP members must be unique train/validation/test.jsonl')
        with archive.open('test.jsonl') as stream:
            for line_number, raw in enumerate(stream, 1):
                if not raw.strip():
                    continue
                row = _load(raw)
                _validate_row(row, name, seen)
                count += 1
                rank = hashlib.sha256(f"{seed}\0{name}\0{row['record_id']}".encode('utf-8')).hexdigest()
                sample = {
                    'dataset': name, 'record_id': row['record_id'], 'row': row,
                    # Exact prefix before the FIRST assistant: no target or metadata.
                    'inference_messages': [{'role':m['role'],'content':m['content']} for m in row['messages'][:2]],
                    'eligibility_status': 'pending_review',
                    'source': {'archive': source['archive'], 'archive_sha256': source['sha256'],
                               'member': 'test.jsonl', 'line_number': line_number,
                               'raw_line_sha256': hashlib.sha256(raw).hexdigest(),
                               'row_sha256': hashlib.sha256(_json(row).encode('utf-8')).hexdigest()},
                }
                # SHA256 collisions are ordered by record_id without comparing rows.
                item = _Candidate(rank, row['record_id'], sample)
                if len(heap) < per_dataset:
                    heapq.heappush(heap, item)
                elif item.key < heap[0].key:
                    heapq.heapreplace(heap, item)
    if count != source['counts']['test']:
        raise ValueError(f'{name}: Test count does not match manifest')
    if count == 0:
        raise ValueError(f'{name}: empty Test split; cannot invent held-out samples')
    selected = [item.sample for item in sorted(heap, key=lambda item: item.key)]
    token_info = source['details'].get('token_count')
    stats = {
        'archive': source['archive'], 'archive_sha256': source['sha256'],
        'declared_splits': source['counts'], 'available_test': count,
        'selected': len(selected), 'denominator': len(selected),
        'limited_test': count < per_dataset,
        'selected_record_ids': [s['record_id'] for s in selected],
        'tokenizer_provenance': token_info.get('tokenizer') if isinstance(token_info, dict) else None,
        'eligibility_status': 'pending_review',
    }
    return selected, stats


class _Candidate:
    """Reverse comparison gives heapq a max-heap over (digest, record_id)."""
    def __init__(self, rank, record_id, sample):
        self.key = (rank, record_id)
        self.sample = sample

    def __lt__(self, other):
        return self.key > other.key


def freeze_evaluation(manifest_path: Path, output: Path, *, per_dataset: int = 10, seed: int = 42) -> dict:
    """Publish samples.jsonl and lock.json only after every source rechecks.

    ``row`` retains all scoring material unchanged; only ``inference_messages``
    is an inference input. Eligibility is deliberately pending even where a
    source flag says true. No tokenizer is loaded and no tokens are truncated
    or recounted: provenance is copied as declared and bound by source hashes.
    """
    manifest_path, output = Path(manifest_path).absolute(), Path(output).absolute()
    if os.path.lexists(output):
        raise FileExistsError(f'Refusing existing output: {output}')
    if type(per_dataset) is not int or per_dataset <= 0 or type(seed) is not int:
        raise ValueError('per_dataset must be a positive integer and seed an integer')
    raw_manifest = manifest_path.read_bytes()
    manifest_hash = hashlib.sha256(raw_manifest).hexdigest()
    manifest = _load(raw_manifest)
    sources = _sources(manifest, manifest_path.parent.resolve())
    output.parent.mkdir(parents=True, exist_ok=True)
    # Same-filesystem staging prevents a partially populated public artifact.
    with tempfile.TemporaryDirectory(prefix='.freeze-evaluation-', dir=output.parent) as temporary:
        stage = Path(temporary) / 'artifact'
        stage.mkdir()
        # Sample private verified copies, not reopen replaceable source paths.
        # Originals are still rehashed before publication; no copied sources
        # are published alongside the small held-out candidate artifact.
        snapshots = Path(temporary)/'verified-sources'
        snapshots.mkdir()
        sample_sources = {}
        for name,source in sources.items():
            snapshot = snapshots/(source['archive']+'.verified')
            shutil.copyfile(source['path'],snapshot)
            if _sha256(snapshot)!=source['sha256']:
                raise ValueError(f'{name}: snapshot SHA256 mismatch')
            sample_sources[name] = {**source,'path':snapshot}
        lock = {
            'version': 1, 'status': 'frozen_evaluation_candidate',
            'training_approved': False, 'baseline_executed': False, 'semantic_ground_truth': False,
            'scope': 'Preparatory held-out candidate only; no inference, scoring or semantic approval.',
            'manifest_sha256': manifest_hash,
            'source_provenance': {key: value for key, value in manifest.items()
                                  if key not in ('datasets', 'build_stats')},
            'tokenizer': manifest.get('tokenizer'),
            'tokenizer_verification': 'Declared provenance only; no tokenizer loaded or independent recount.',
            'sampling': {'per_dataset': per_dataset, 'seed': seed, 'split': 'test',
                         'algorithm': 'sha256(seed\\0dataset\\0record_id), ascending min-k per dataset'},
            'verification': {'archive_hashes': 'all_eight_before_and_after',
                             'zip_members': 'exact_unique_train_validation_test',
                             'row_schema_and_counts': 'test_only',
                             'train_validation_payloads_read': False,
                             'cross_split_leakage_audited': False},
            'eligibility_status': 'pending_review', 'datasets': {},
        }
        with (stage / 'samples.jsonl').open('x', encoding='utf-8', newline='\n') as stream:
            for name, source in sources.items():
                selected, stats = _select(sample_sources[name], name, per_dataset, seed)
                lock['datasets'][name] = stats
                for sample in selected:
                    stream.write(_json(sample) + '\n')
        lock['samples_sha256'] = _sha256(stage / 'samples.jsonl')
        (stage / 'lock.json').write_text(_json(lock) + '\n', encoding='utf-8')
        # Rehash every archive, including ones processed before the last Test
        # row, and the exact manifest bytes immediately before publication.
        for name, source in sources.items():
            if _sha256(source['path']) != source['sha256']:
                raise ValueError(f'{name}: final archive SHA256 mismatch')
        if _sha256(manifest_path) != manifest_hash:
            raise ValueError('Final manifest SHA256 mismatch')
        if os.path.lexists(output):
            raise FileExistsError(f'Refusing existing output: {output}')
        # Windows rename refuses existing destinations, including empty dirs.
        stage.rename(output)
    return lock


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest_path', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--per-dataset', type=int, default=10)
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()
    try:
        result = freeze_evaluation(args.manifest_path, args.output,
                                   per_dataset=args.per_dataset, seed=args.seed)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        parser.exit(1, f'Freeze refused: {error}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
