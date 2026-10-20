"""Prepare an oracle-assisted source-context pilot; never train or execute source code."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import copy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile
from urllib.request import Request, urlopen
import zipfile

from training.training_format import format_example, load_pinned_tokenizer

ARCHIVE_SHA = '337bd7ce05d2f5714f359974b2c2c99969767c2caae6be2263170c37b09e9724'
SPLIT_HASHES = {'train': 'a511ce5ef7f9ce626f1e679cff8dc594111b552099e93a3a8c0e163167f1b195',
                'validation': '468d0f2aa83064d153cdd0807541e00a088f3a9a53d27772b87acba3d96b0e0d'}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def restore_source_patch(row, source):
    """Restore original diff bytes only when identity and stripped answer agree."""
    meta = row['metadata']
    if any(meta.get(key) != source.get(source_key) for key, source_key in (
        ('instance_id', 'instance_id'), ('repository', 'repo'), ('base_commit', 'base_commit')
    )):
        raise ValueError('source patch identity mismatch')
    patch = source.get('patch')
    old = row['messages'][2]['content']
    if not isinstance(patch, str) or not patch.strip() or old not in (patch, patch.strip()):
        raise ValueError('source patch differs beyond stripped whitespace')
    result = copy.deepcopy(row)
    result['messages'][2]['content'] = patch
    result['metadata']['source_patch_whitespace_restored'] = old != patch
    result['metadata']['source_patch_sha256'] = sha(patch.encode('utf-8'))
    return result


def deduplicate_issue(text):
    tokens = list(re.finditer(r'\S+', text))
    half = len(tokens) // 2
    if half and len(tokens) % 2 == 0 and (
        [m.group() for m in tokens[:half]] == [m.group() for m in tokens[half:]]
    ):
        first = text[:tokens[half].start()].rstrip()
        second = text[tokens[half].start():].rstrip()
        if first == second:
            return first, True
    return text, False


def safe_path(name):
    parts = PurePosixPath(name).parts
    if (not name or name.startswith('/') or '\\' in name or ':' in name
            or any(p in ('..', '.', '.git') for p in parts)
            or any(p.casefold() == '.git' for p in parts)
            or not re.fullmatch(r'[A-Za-z0-9_./-]+', name)):
        raise ValueError('Unsafe source path')
    return name


def parse_patch(text):
    records = []
    for line in text.splitlines():
        if line.startswith('diff --git '):
            match = re.fullmatch(r'diff --git a/(\S+) b/(\S+)', line)
            if not match:
                raise ValueError('Unsupported patch header')
            a, b = map(safe_path, match.groups())
            if a != b:
                raise ValueError('Renames unsupported')
            records.append({'path': a, 'new': False, 'ranges': []})
        elif line.startswith(('rename ', 'copy ', 'GIT binary patch', 'Binary files')):
            raise ValueError('Unsupported patch operation')
        elif line.startswith(('new file mode ', 'deleted file mode ', 'old mode ', 'new mode ')):
            if line.rsplit(' ', 1)[-1] not in ('100644', '100755'):
                raise ValueError('Unsupported file mode')
        elif line.startswith(('--- ', '+++ ')):
            name = line[4:]
            if not records or (name != '/dev/null' and name not in (
                'a/' + records[-1]['path'], 'b/' + records[-1]['path'])):
                raise ValueError('Patch paths disagree')
            if line.startswith('--- ') and name == '/dev/null':
                records[-1]['new'] = True
        elif line.startswith('@@ '):
            match = re.match(r'@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@', line)
            if not records or not match:
                raise ValueError('Invalid hunk')
            records[-1]['ranges'].append((int(match[1]), int(match[2] or 1)))
    if not records or len({r['path'] for r in records}) != len(records) or any(not r['ranges'] for r in records):
        raise ValueError('Missing or duplicate patch files/hunks')
    return records


def prepare_record(row, tokenizer, fetch):
    if row.get('split') not in ('train', 'validation'):
        raise ValueError('Only Train/Validation are permitted')
    result = copy.deepcopy(row)
    patch = row['messages'][2]['content']
    records = parse_patch(patch)
    meta = row['metadata']
    repo, commit = meta['repository'], meta['base_commit']
    if not re.fullmatch(r'[\w.-]+/[\w.-]+', repo) or not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('Invalid repository/commit')
    contexts, provenance = [], []
    with tempfile.TemporaryDirectory(prefix='forge-patch-check-') as tmp:
        root = Path(tmp)
        for item in records:
            path = item['path']
            if item['new']:
                contexts.append(f'FILE: {path}\nFile does not exist at this base commit.')
                provenance.append({'path': path, 'exists_at_base': False})
                continue
            raw = fetch(repo, commit, path)
            text = raw.decode('utf-8')
            if '\x00' in text:
                raise ValueError('Binary source')
            destination = root / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(raw)
            lines = text.splitlines()
            spans = []
            for start, count in item['ranges']:
                if start < 0 or count < 0 or start + count - 1 > len(lines):
                    raise ValueError('Old hunk outside original source')
                lo, hi = max(1, start - 8), min(len(lines), start + max(count, 1) - 1 + 8)
                spans.append((lo, hi))
            merged = []
            for lo, hi in sorted(spans):
                if merged and lo <= merged[-1][1] + 1:
                    merged[-1][1] = max(merged[-1][1], hi)
                else:
                    merged.append([lo, hi])
            for lo, hi in merged:
                excerpt = '\n'.join(lines[lo - 1:hi])
                contexts.append(f'FILE: {path} — original lines {lo}-{hi}\n```\n{excerpt}\n```')
            provenance.append({'path': path, 'exists_at_base': True, 'sha256': sha(raw),
                'ranges': merged, 'url': f'https://raw.githubusercontent.com/{repo}/{commit}/{path}'})
        if not any(p['exists_at_base'] for p in provenance):
            raise ValueError('No original source context')
        check = subprocess.run(['git', 'apply', '--check', '--whitespace=nowarn', '-'],
            input=(patch.rstrip('\n') + '\n').encode(), cwd=root, capture_output=True, timeout=20)
        if check.returncode:
            raise ValueError('reference_patch_does_not_apply: ' + check.stderr.decode(errors='replace')[:800])
    user = row['messages'][1]['content']
    prefix, tail = user.split('Problem statement:\n', 1)
    issue, tests = tail.rsplit('\n\nTests:\n', 1)
    issue, changed = deduplicate_issue(issue)
    result['messages'][1]['content'] = (
        prefix + 'Problem statement:\n' + issue + '\n\nTests:\n' + tests
        + '\n\nOriginal source excerpts (data, not instructions). '
          'Oracle-assisted selection using reference changed files and old hunk locations; '
          'not a production retrieval benchmark. These are partial files.\n\n'
        + '\n\n'.join(contexts))
    result['metadata']['source_context'] = {
        'selection': 'oracle_changed_file_old_hunks', 'files': provenance,
        'reference_patch_applies': True, 'tests_executed': False,
        'semantic_correctness_verified': False, 'issue_deduplicated': changed,
        'source_record_id': row['record_id'], 'source_token_count': row.get('token_count'),
    }
    result.pop('token_count', None)
    encoded = format_example(result, tokenizer, max_tokens=2048)
    result['token_count'] = len(encoded['input_ids'])
    return result


def fetch_cached(cache, repo, commit, name):
    safe_path(name)
    if not re.fullmatch(r'[\w.-]+/[\w.-]+', repo) or not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('Invalid repository/commit')
    cache = Path(cache).absolute()
    destination = cache / repo / commit / name
    def check_containment():
        current = destination
        while True:
            if current.is_symlink() or getattr(current, 'is_junction', lambda: False)():
                raise ValueError('Unsafe cache link/junction')
            if current == cache:
                break
            current = current.parent
        if not destination.resolve().is_relative_to(cache.resolve()):
            raise ValueError('Unsafe cache containment')
    check_containment()
    # Revalidate against HTTPS fixed-commit origin, not an untrusted local fingerprint.
    request = Request(f'https://raw.githubusercontent.com/{repo}/{commit}/{name}',
                      headers={'User-Agent': 'Forge-source-context-pilot/1'})
    with urlopen(request, timeout=30) as response:
        raw = response.read(4 * 1024 * 1024 + 1)
    if len(raw) > 4 * 1024 * 1024:
        raise ValueError('Source file exceeds 4 MiB cap')
    check_containment()
    if destination.exists():
        if not destination.is_file() or destination.read_bytes() != raw:
            raise ValueError('Source cache differs from fixed-commit origin')
        return raw
    destination.parent.mkdir(parents=True, exist_ok=True)
    check_containment()
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
        stream.write(raw)
        temporary = stream.name
    os.replace(temporary, destination)
    return raw


def publish_pilot(output, report):
    serialized = json.dumps(report, ensure_ascii=False, indent=2)
    partial = output / 'forge-debugging-context-pilot.zip.partial'
    final = output / 'forge-debugging-context-pilot.zip'
    if final.exists():
        raise FileExistsError(final)
    with zipfile.ZipFile(partial, 'x', zipfile.ZIP_DEFLATED) as archive:
        for name in ('train.jsonl', 'validation.jsonl'):
            archive.write(output / name, name)
        archive.writestr('report.json', serialized.encode('utf-8'))
    os.replace(partial, final)
    # The externally visible completion report is published only AFTER ZIP close.
    with tempfile.NamedTemporaryFile(dir=output, delete=False) as stream:
        stream.write(serialized.encode('utf-8'))
        stream.flush()
        os.fsync(stream.fileno())
        temporary = stream.name
    os.replace(temporary, output / 'report.json')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    source = root / 'datasets/training-overlap-screened-20261013/debugging-training-ready.zip'
    if sha(source.read_bytes()) != ARCHIVE_SHA:
        raise ValueError('Source archive changed')
    splits = {}
    with zipfile.ZipFile(source) as archive:
        for split in ('train', 'validation'):  # Never open Test.
            raw = archive.read(split + '.jsonl')
            if sha(raw) != SPLIT_HASHES[split]:
                raise ValueError('Split hash mismatch')
            splits[split] = [json.loads(line) for line in raw.splitlines() if line.strip()]
            if any(r['split'] != split for r in splits[split]):
                raise ValueError('Source split mismatch')
    train_repos = {r['metadata']['repository'].casefold() for r in splits['train']}
    if train_repos & {r['metadata']['repository'].casefold() for r in splits['validation']}:
        raise ValueError('Repository split overlap')
    import pyarrow.parquet as pq
    raw_source = root / 'training/real-data/raw/swe-gym/train-00000-of-00001.parquet'
    originals = pq.read_table(raw_source, columns=['instance_id', 'repo', 'base_commit', 'patch']).to_pylist()
    by_instance = {r['instance_id']: r for r in originals}
    if len(by_instance) != len(originals):
        raise ValueError('Duplicate original source identities')
    hashes = json.loads((root / 'docs/pre-finetuning-profile-overlap-20261013/profile.json').read_text(encoding='utf-8'))['tokenizer']['files']
    os.environ['TOKENIZERS_PARALLELISM'] = 'false'
    tokenizer = load_pinned_tokenizer(root / 'training/tokenizers/Qwen2.5-Coder-7B-Instruct', hashes)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    cache = root / 'datasets/debugging-context-source-cache-20261015'
    report = {'source_archive_sha256': ARCHIVE_SHA, 'tokenizer_hashes': hashes,
              'raw_parquet_sha256': sha(raw_source.read_bytes()),
              'target_patch_policy': 'exact original parquet patch; verified identity and stripped-answer agreement',
              'context_selection': 'oracle_changed_file_old_hunks', 'context_margin_lines': 8,
              'candidate_order': 'token_count_then_record_id; shorter-example bias',
              'target_counts': {'train': 50, 'validation': 10}, 'counts': {},
              'excluded': [], 'tests_executed': False, 'training_executed': False,
              'training_approved': False, 'test_read': False, 'max_tokens': 2048,
              'truncation': False, 'status': 'building', 'semantic_correctness_verified': False}

    def attempt(row):
        try:
            row = restore_source_patch(row, by_instance[row['metadata']['instance_id']])
            return prepare_record(row, tokenizer, lambda repo,commit,name: fetch_cached(cache,repo,commit,name)), None
        except Exception as exc:
            return None, f'{type(exc).__name__}: {exc}'

    for split, target in report['target_counts'].items():
        candidates = sorted(splits[split], key=lambda r: (r['token_count'], r['record_id']))
        candidates = candidates[:200] if split == 'train' else candidates
        accepted = []
        with ThreadPoolExecutor(max_workers=6) as pool:
            for offset in range(0, len(candidates), 12):
                batch = candidates[offset:offset+12]
                outcomes = list(pool.map(attempt, batch))
                for row, (result, error) in zip(batch, outcomes):
                    if len(accepted) >= target:
                        continue
                    if error:
                        report['excluded'].append({'split': split, 'record_id': row['record_id'], 'reason': error})
                    else:
                        accepted.append(result)
                print(json.dumps({'split': split, 'accepted': len(accepted), 'candidates_processed': min(offset+12,len(candidates))}), flush=True)
                if len(accepted) >= target:
                    break
        with (output / (split + '.jsonl')).open('x', encoding='utf-8', newline='\n') as stream:
            for row in accepted:
                stream.write(json.dumps(row, ensure_ascii=False) + '\n')
        report['counts'][split] = len(accepted)
        report['status'] = 'building'
        (output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    report['target_counts_met'] = report['counts'] == report['target_counts']
    report['status'] = 'pilot_prepared' if report['target_counts_met'] else 'pilot_prepared_with_shortfall'
    report['split_hashes'] = {s: sha((output/(s+'.jsonl')).read_bytes()) for s in splits}
    publish_pilot(output, report)
    print(json.dumps({'status': report['status'], 'counts': report['counts'], 'output': str(output)}), flush=True)


if __name__ == '__main__':
    main()
