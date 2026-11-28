"""Read-only structural/token/exact-overlap audit of current per-agent files."""
import collections
import hashlib
import json
import os
from pathlib import Path
import re
import time

os.environ['TOKENIZERS_PARALLELISM'] = 'false'
from transformers import AutoTokenizer

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs/section1-audit-20261117'
TOKENIZER = ROOT / 'training/tokenizers/Qwen2.5-Coder-7B-Instruct'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    tok = AutoTokenizer.from_pretrained(str(TOKENIZER), local_files_only=True)
    index = {'conversation': {}, 'user': {}}
    collisions = {k: {} for k in index}
    stats = []
    samples = []
    start = time.time()
    for manifest in sorted((ROOT / 'datasets').glob('*/manifest.json')):
        meta = json.loads(manifest.read_text(encoding='utf-8'))
        for split, spec in meta['splits'].items():
            path = manifest.parent / spec['file']
            stat = {'agent': manifest.parent.name, 'split': split, 'records': 0,
                    'schema_errors': 0, 'metadata_errors': 0, 'over_limit': 0,
                    'max_tokens': 0, 'token_total': 0, 'missing_id': 0,
                    'explicit_repo_metadata': 0, 'license_flags': collections.Counter(),
                    'errors_sample': []}
            rawhash = hashlib.sha256()
            batch = []
            def flush():
                if not batch:
                    return
                counts = tok.apply_chat_template([x[1]['messages'] for x in batch], tokenize=True,
                                                add_generation_prompt=False, truncation=False)
                for (line, row), ids in zip(batch, counts):
                    n = len(ids)
                    stat['max_tokens'] = max(stat['max_tokens'], n)
                    stat['token_total'] += n
                    stat['over_limit'] += n > 2048
                    if n > 2048 and len(stat['errors_sample']) < 20:
                        stat['errors_sample'].append({'line': line, 'tokens': n})
                batch.clear()
            with path.open('rb') as f:
                for line, raw in enumerate(f, 1):
                    rawhash.update(raw)
                    stat['records'] += 1
                    try:
                        row = json.loads(raw)
                        m = row['messages']
                        assert len(m) == 3 and [x['role'] for x in m] == ['system', 'user', 'assistant']
                        assert all(isinstance(x['content'], str) and x['content'].strip() for x in m)
                    except (ValueError, KeyError, TypeError, AssertionError):
                        stat['schema_errors'] += 1
                        continue
                    stat['metadata_errors'] += not (row.get('agent') == stat['agent'] and row.get('split') == split and row.get('source') == meta['source'])
                    stat['license_flags'][str(row.get('license_review'))] += 1
                    stat['missing_id'] += row.get('id') in (None, '')
                    stat['explicit_repo_metadata'] += any(row.get(k) for k in ('repo', 'repository', 'repo_name', 'project')) is True
                    ref = {'agent': stat['agent'], 'split': split, 'line': line}
                    texts = {'conversation': json.dumps(m, sort_keys=True, ensure_ascii=False), 'user': m[1]['content']}
                    for kind, text in texts.items():
                        # Whitespace normalization only; no fuzzy clone guarantee.
                        key = digest(re.sub(r'\s+', ' ', text).strip().encode())
                        old = index[kind].get(key)
                        if old is None:
                            index[kind][key] = ref
                        elif key in collisions[kind]:
                            collisions[kind][key].append(ref)
                        else:
                            collisions[kind][key] = [old, ref]
                    if line <= 4:
                        samples.append({'agent':stat['agent'],'split':split,'line':line,'record':row})
                    batch.append((line, row))
                    if len(batch) >= 128:
                        flush()
            flush()
            stat['sha256'] = rawhash.hexdigest()
            stat['hash_matches_manifest'] = stat['sha256'] == spec['sha256']
            stat['count_matches_manifest'] = stat['records'] == spec['records']
            stats.append(stat)
            (OUT / 'progress.json').write_text(json.dumps(stats, indent=2), encoding='utf-8')
            print(stat['agent'], split, stat['records'], 'over_limit', stat['over_limit'], flush=True)
    overlap = {}
    for kind, groups in collisions.items():
        cross = {h: refs for h, refs in groups.items() if len({r['split'] for r in refs}) > 1}
        overlap[kind] = {'cross_split_groups': len(cross), 'record_memberships': sum(map(len,cross.values())), 'within_or_cross_duplicate_groups':len(groups)}
        (OUT / f'{kind}-cross-split.json').write_text(json.dumps(cross,indent=2),encoding='utf-8')
    report = {'scope':'All current JSONL records; whitespace-normalized exact comparison only. No external benchmark or fuzzy clone clearance.',
              'tokenizer_hashes':{p.name:digest(p.read_bytes()) for p in TOKENIZER.glob('*.json')},
              'elapsed_seconds':time.time()-start,'files':stats,'overlap':overlap,'training_approved':False}
    (OUT/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    (OUT/'review-samples.json').write_text(json.dumps(samples,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Audit complete; training approval remains false',flush=True)

if __name__ == '__main__':
    main()
