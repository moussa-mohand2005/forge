"""Derive a non-overwriting bundle with joint held-out grouping and honest contracts.

This repairs specific audit blockers, not the unresolved semantic quality of
all targets. No dataset code is executed. Source record IDs remain provenance
identities; edited conversations get their own SHA256 in blocker_repair.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import shutil
import tempfile
import zipfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from training.prepare_training_archives import _default_token_counter
from training.validate_training_gate import validate_manifest
from training.verify_prepared_bundle import sha256_file, verify_bundle

SPLITS = ('train', 'validation', 'test')
PRIORITY = {split: index for index, split in enumerate(SPLITS)}
REFINEMENT = 'code-review-code-refinement'
QUALITY = 'code-review-diff-quality'
REFINEMENT_INSTRUCTION = ('Revise the code using this review comment. Return only the revised diff excerpt '
                          'in the source dataset format, preserving diff markers and context; not a complete file.')
QUALITY_INSTRUCTION = ('Predict the source dataset review label (0 or 1) for this change. '
                       'Return only the numeric source label. This is not a bug, security, or high/low-quality verdict.')


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def repository_key(metadata, *, review):
    value = next((metadata.get(k) for k in ('repository', 'repo', 'repository_url', 'proj') if metadata.get(k)), None)
    if not isinstance(value, str) or not value.strip():
        raise ValueError('Missing repository provenance')
    value = value.strip().lower().replace('\\', '/')
    if value.startswith(('https://', 'http://', 'git://', 'ssh://')):
        parsed = urlsplit(value)
        host = parsed.hostname or ''
        value = parsed.path.strip('/')
        if host not in ('github.com', 'www.github.com'):
            value = host + '/' + value
    elif value.startswith('git@github.com:'):
        value = value[len('git@github.com:'):]
    value = value.rstrip('/').removesuffix('.git')
    if not value:
        raise ValueError('Empty repository provenance')
    # CodeReviewer proj uses owner-repo while Refinement uses owner/repo.
    # Conservatively merge ambiguous slug aliases; this can discard extra rows,
    # never relax separation. Do not apply this aliasing to unrelated sources.
    return value.replace('/', '-') if review else value


def iter_archive(path):
    with zipfile.ZipFile(path) as archive:
        if sorted(archive.namelist()) != sorted(s+'.jsonl' for s in SPLITS):
            raise ValueError(f'Unexpected ZIP members: {path.name}')
        for split in SPLITS:
            with archive.open(split+'.jsonl') as stream:
                for raw in stream:
                    if raw.strip():
                        row = json.loads(raw)
                        if row.get('split') != split:
                            raise ValueError('Record split does not match ZIP member')
                        yield row


def grouping_keys(name, row):
    review = name.startswith('code-review-')
    if not review and name != 'code-analysis':
        return []
    namespace = 'review' if review else 'analysis'
    repo = repository_key(row.get('metadata') or {}, review=review)
    keys = [namespace+':repo:'+repo]
    if not review:
        return keys
    user = row['messages'][1]['content']
    keys.append('review:input:'+digest(user))
    if '\n\nOriginal code:\n' not in user:
        raise ValueError('Unknown Code Review contract')
    body = user.split('\n\nOriginal code:\n', 1)[1]
    if name == REFINEMENT:
        # Last structural delimiter, so quoted delimiters in source are retained.
        if '\n\nReview comment:\n' not in body:
            raise ValueError('Unknown Refinement contract')
        code = body.rsplit('\n\nReview comment:\n', 1)[0]
    else:
        if '\n\nDiff:\n' not in body:
            raise ValueError('Unknown review diff contract')
        code = body.rsplit('\n\nDiff:\n', 1)[0]
        keys.append('review:payload:'+digest('Original code:\n'+body))
    keys.append('review:original:'+digest(code))
    meta = row.get('metadata') or {}
    if meta.get('id') is not None:
        keys.append('review:source:'+repo+':'+str(meta['id'])+':'+str(meta.get('idx')))
    if meta.get('ids'):
        keys.append('review:refinement-source:'+repo+':'+json.dumps(meta['ids'], separators=(',', ':')))
    return keys


class Groups:
    """Union-find over provenance keys, carrying the strongest original split."""
    def __init__(self):
        self.parent, self.size, self.priority = {}, {}, {}

    def find(self, key):
        if key not in self.parent:
            self.parent[key], self.size[key], self.priority[key] = key, 1, -1
        root = key
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[key] != key:
            parent = self.parent[key]
            self.parent[key] = root
            key = parent
        return root

    def add(self, keys, split):
        root = self.find(keys[0])
        for key in keys[1:]:
            other = self.find(key)
            if root == other:
                continue
            if self.size[root] < self.size[other]:
                root, other = other, root
            self.parent[other] = root
            self.size[root] += self.size[other]
            self.priority[root] = max(self.priority[root], self.priority[other])
        self.priority[root] = max(self.priority[root], PRIORITY[split])

    def chosen_split(self, keys):
        return SPLITS[self.priority[self.find(keys[0])]]


def rewrite_contract(name, row):
    result = copy.deepcopy(row)
    user = result['messages'][1]['content']
    if name == REFINEMENT:
        if user.startswith(REFINEMENT_INSTRUCTION+'\n\nOriginal code:\n') and '\n\nChange context:\n' not in user:
            return result
        old = 'Improve the code according to this review comment. Return revised code only.'
        if not user.startswith(old+'\n\nOriginal code:\n') or '\n\nChange context:\n' not in user:
            raise ValueError('Unknown Refinement contract')
        # The hunk can disclose the desired answer. Keep only old code + review.
        body = user[len(old):].rsplit('\n\nChange context:\n', 1)[0]
        result['messages'][1]['content'] = REFINEMENT_INSTRUCTION+body
    elif name == QUALITY:
        if user.startswith(QUALITY_INSTRUCTION+'\n\nOriginal code:\n') and result['messages'][2]['content'] in ('0', '1'):
            return result
        old = 'Classify this code change. Return only 0 for low quality or 1 for high quality.'
        if not user.startswith(old+'\n\nOriginal code:\n') or result['messages'][2]['content'] not in ('0', '1'):
            raise ValueError('Unknown Diff Quality contract or label')
        result['messages'][1]['content'] = QUALITY_INSTRUCTION+user[len(old):]
    return result


def audit_group_separation(bundle_dir):
    """Independently scan emitted records; all component keys must be split-pure."""
    manifest = json.loads((bundle_dir/'manifest.json').read_text(encoding='utf-8'))
    seen, conflicts, counts = {}, set(), Counter()
    for name in manifest['datasets']:
        for row in iter_archive(bundle_dir/(name+'-training-ready.zip')):
            counts[name] += 1
            for key in grouping_keys(name, row):
                if key in seen and seen[key] != row['split']:
                    conflicts.add(key)
                seen[key] = row['split']
    return {'cross_split_keys': len(conflicts), 'checked_keys': len(seen),
            'records': dict(counts), 'scope': 'Known provenance, exact input/original-code/payload keys; not fuzzy or benchmark clearance.'}


def repair_bundle(source_dir, output_dir, *, token_counter, max_tokens=2048):
    if output_dir.exists():
        raise FileExistsError(f'Refusing to overwrite: {output_dir}')
    if max_tokens <= 0:
        raise ValueError('max_tokens must be positive')
    source_manifest = source_dir/'manifest.json'
    original_manifest_hash = sha256_file(source_manifest)
    manifest = json.loads(source_manifest.read_text(encoding='utf-8'))
    sources = {}
    for name in manifest['datasets']:
        if any(c in name for c in ('/', '\\', ':')) or name in ('.', '..'):
            raise ValueError('Unsafe dataset name')
        path = source_dir/(name+'-training-ready.zip')
        expected = manifest['build_stats'][name]['sha256']
        if sha256_file(path) != expected:
            raise ValueError(f'Source SHA256 mismatch: {name}')
        sources[name] = path
    groups = Groups()
    missing_provenance = set()
    for name, path in sources.items():
        if name.startswith('code-review-') or name == 'code-analysis':
            for row in iter_archive(path):
                try:
                    keys = grouping_keys(name, row)
                except ValueError as error:
                    if 'repository provenance' not in str(error):
                        raise
                    missing_provenance.add((name, row['record_id']))
                    continue
                groups.add(keys, row['split'])
            print(json.dumps({'indexed': name}), flush=True)
    output_dir.mkdir(parents=True)
    stats = {}
    with (output_dir/'exclusions.jsonl').open('x', encoding='utf-8') as exclusions:
        for name, path in sources.items():
            output = output_dir/(name+'-training-ready.zip')
            item = {'processed': 0, 'accepted': 0, 'rewritten': 0, 'rejected': Counter(), 'splits': Counter({s: 0 for s in SPLITS})}
            stats[name] = item
            if not name.startswith('code-review-') and name != 'code-analysis':
                shutil.copy2(path, output)
                for row in iter_archive(output):
                    item['processed'] += 1
                    item['accepted'] += 1
                    item['splits'][row['split']] += 1
                print(json.dumps({'copied': name, 'accepted': item['accepted']}), flush=True)
                continue
            with tempfile.TemporaryDirectory(prefix='repair-', dir=output_dir) as work:
                handles = {s: (Path(work)/(s+'.jsonl')).open('w', encoding='utf-8') for s in SPLITS}
                try:
                    for row in iter_archive(path):
                        item['processed'] += 1
                        split = row['split']
                        if (name, row['record_id']) in missing_provenance:
                            chosen, reason = None, 'missing_repository_provenance'
                        else:
                            chosen = groups.chosen_split(grouping_keys(name, row))
                            reason = 'joint_group_split_conflict' if chosen != split else None
                        changed = name in (REFINEMENT, QUALITY)
                        if reason is None and changed:
                            row = rewrite_contract(name, row)
                            value = token_counter(row['messages'])
                            if type(value) is not int or value < 0:
                                raise ValueError('Invalid tokenizer count')
                            row['token_count'] = value
                            if value > max_tokens:
                                reason = 'token_budget_exceeded_after_rewrite'
                            else:
                                row['blocker_repair'] = {
                                    'version': 1, 'source_record_id': row['record_id'],
                                    'original_split': split, 'target_preserved': True,
                                    'conversation_sha256': digest(json.dumps(row['messages'], ensure_ascii=False, sort_keys=True)),
                                    'token_count_recomputed': True,
                                }
                                item['rewritten'] += 1
                        if reason:
                            item['rejected'][reason] += 1
                            exclusions.write(json.dumps({'dataset': name, 'record_id': row['record_id'],
                                                        'original_split': split, 'reason': reason, 'group_split': chosen})+'\n')
                        else:
                            handles[split].write(json.dumps(row, ensure_ascii=False)+'\n')
                            item['accepted'] += 1
                            item['splits'][split] += 1
                        if item['processed'] % 5000 == 0:
                            print(json.dumps({'dataset': name, 'processed': item['processed'], 'accepted': item['accepted']}), flush=True)
                finally:
                    for handle in handles.values():
                        handle.close()
                with zipfile.ZipFile(output, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                    for split in SPLITS:
                        archive.write(Path(work)/(split+'.jsonl'), arcname=split+'.jsonl')
            print(json.dumps({'finished': name, **item}), flush=True)
    verified = verify_bundle(source_manifest, output_dir, max_tokens=max_tokens)
    verified['scope'] = 'Token/schema verification plus specific joint grouping/contract repairs; semantic approval remains pending.'
    # Old repository-overlap and license-value counts are stale after exclusions.
    for details in verified['datasets'].values():
        details.pop('repository_overlap', None)
        if 'license' in details:
            details['license'].pop('record_values', None)
    with (output_dir/'manifest.json').open('x', encoding='utf-8') as stream:
        json.dump(verified, stream, ensure_ascii=False, indent=2)
    separation = audit_group_separation(output_dir)
    if separation['cross_split_keys']:
        raise ValueError('Cross-split leakage remains')
    gate = validate_manifest(output_dir/'manifest.json', max_tokens=max_tokens)
    if not gate['ready']:
        raise ValueError(f'Token gate failed: {gate["errors"]}')
    if sha256_file(source_manifest) != original_manifest_hash:
        raise ValueError('Source manifest changed during repair')
    for name, path in sources.items():
        if sha256_file(path) != manifest['build_stats'][name]['sha256']:
            raise ValueError(f'Source SHA256 changed: {name}')
    report = {'status': 'specific_blockers_repaired_semantic_review_pending', 'training_approved': False,
              'source_manifest_sha256': original_manifest_hash,
              'manifest_sha256': sha256_file(output_dir/'manifest.json'),
              'split_policy': 'Exclude lower-priority original records; test > validation > train; never move records.',
              'source_archives_unchanged': True, 'max_tokens': max_tokens, 'datasets': stats,
              'separation': separation, 'token_gate': gate,
              'remaining': ['Resolve semantic sample decisions and uncertainties',
                            'Near-duplicate/fork and benchmark contamination review',
                            'Balance tasks/languages after exclusions; source training_ready=false remains unresolved']}
    for filename, data in [('repair-report.json', report), ('gate-validation.json', gate), ('group-separation.json', separation)]:
        with (output_dir/filename).open('x', encoding='utf-8') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source_dir', type=Path)
    parser.add_argument('output_dir', type=Path)
    parser.add_argument('--tokenizer-path', required=True, type=Path)
    parser.add_argument('--max-tokens', default=2048, type=int)
    args = parser.parse_args()
    report = repair_bundle(args.source_dir, args.output_dir, token_counter=_default_token_counter(args.tokenizer_path), max_tokens=args.max_tokens)
    print(json.dumps({'status': report['status'], 'separation': report['separation'], 'training_approved': False}))


if __name__ == '__main__':
    main()
