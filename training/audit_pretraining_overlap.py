"""Manifest-bound cross-task/benchmark overlap audit, without executing source.

Exact token-sequence matches plus approximate MinHash retrieval followed by
exact token-5-shingle Jaccard confirmation. Absence of matches is not universal
fork/benchmark clearance: renames, substrings and retrieval misses remain.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import tempfile
import zipfile
from collections import Counter
from contextlib import closing
from pathlib import Path

import numpy as np

from training.verify_prepared_bundle import sha256_file

TOKEN = re.compile(r'`(?:\\.|[^`\\])*`|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|/(?![/*])(?:\\.|\[(?:\\.|[^\]\\])*\]|[^/\\\n])+/[a-z]*|\w+|[^\w\s]')
PRIORITY = {'train':0,'validation':1,'test':2,'benchmark':3}
THRESHOLD = .90
EXPECTED_DATASETS = {'code-analysis','code-review-code-refinement','code-review-comment-generation',
                     'code-review-diff-quality','debugging','devops','documentation','test-generation'}


def record_views(name, row):
    user = row['messages'][1]['content']
    base = {k:row[k] for k in ('record_id','split')}
    base['dataset'] = name
    forms = []
    def add(kind,text):
        if text.strip(): forms.append({**base,'kind':kind,'text':text})
    if name.startswith('code-review-'):
        body = user.split('\n\nOriginal code:\n',1)[1]
        delimiter = '\n\nReview comment:\n' if name.endswith('code-refinement') else '\n\nDiff:\n'
        code = body.rsplit(delimiter,1)[0]
        add('code',code)
        add('review_payload',body)
    elif name == 'code-analysis':
        add('code',user.split('\n',1)[1])
    elif name == 'documentation':
        if '\n\nFunction code:\n' in user:
            add('code',user.split('\n\nFunction code:\n',1)[1])
        else: raise ValueError('Unknown documentation contract')
    elif name == 'test-generation':
        add('code',user.split('\n\nFocal method code:\n',1)[1])
    elif name == 'devops':
        add('request',user.split('\n\nRequest:\n',1)[1])
    elif name == 'debugging':
        add('issue',user.split('\n\nProblem statement:\n',1)[1])
    else: raise ValueError('Unknown dataset contract: '+name)
    return forms


def _shingles(tokens):
    return {tuple(tokens[i:i+5]) for i in range(len(tokens)-4)}


def _features(tokens):
    return {int.from_bytes(hashlib.blake2b(json.dumps(s,ensure_ascii=False).encode(),digest_size=8).digest(),'little')
            for s in _shingles(tokens)}


def detect_overlaps(views, database):
    """Views must arrive benchmark > test > validation > train; no silent caps.

    Only held-out/benchmark forms are indexed, bounding disk use. All candidates
    are checked; no in-memory corpus or all-pairs scan is required.
    """
    rng = np.random.RandomState(42)
    a = rng.randint(1,2**32,size=32,dtype=np.uint64)
    b = rng.randint(0,2**32,size=32,dtype=np.uint64)
    def bands(features):
        if not features:return []
        values = np.array([f & 0xffffffff for f in features],dtype=np.uint64)
        signature = ((a[:,None]*values[None,:]+b[:,None]) % np.uint64(2**61-1)).min(axis=1)
        signature = (signature & np.uint64(0xffffffff)).astype('>u4')
        return [bytes([i])+signature[i*4:(i+1)*4].tobytes() for i in range(8)]
    with closing(sqlite3.connect(database)) as db:
        db.executescript('''
            PRAGMA journal_mode=OFF;
            PRAGMA synchronous=OFF;
            CREATE TABLE forms(id INTEGER PRIMARY KEY, kind TEXT, split TEXT, exact BLOB, ref TEXT, tokens TEXT, features BLOB);
            CREATE INDEX exact_lookup ON forms(kind,exact,split);
            CREATE TABLE bands(kind TEXT, band BLOB, split TEXT, form INTEGER);
            CREATE INDEX band_lookup ON bands(kind,band,split);
        ''')
        previous_priority = 3
        for view in views:
            priority = PRIORITY[view['split']]
            if priority > previous_priority: raise ValueError('Views are not in held-out priority order')
            previous_priority = priority
            tokens = TOKEN.findall(view['text'])
            if not tokens:continue
            normalized = json.dumps(tokens,ensure_ascii=False,separators=(',',':'))
            exact = hashlib.sha256(normalized.encode()).digest()
            features = _features(tokens)
            keys = bands(features)
            ref = {k:view[k] for k in ('dataset','record_id','split','kind')}
            candidates = {r[0] for r in db.execute('SELECT id FROM forms WHERE kind=? AND exact=? AND split!=?',(view['kind'],exact,view['split']))}
            for key in keys:
                candidates.update(r[0] for r in db.execute('SELECT form FROM bands WHERE kind=? AND band=? AND split!=?',(view['kind'],key,view['split'])))
            for candidate in sorted(candidates):
                old_ref,old_tokens,old_features = db.execute('SELECT ref,tokens,features FROM forms WHERE id=?',(candidate,)).fetchone()
                old_ref = json.loads(old_ref)
                if old_ref['split'] == view['split']:continue
                if old_ref['dataset']==view['dataset'] and old_ref['record_id']==view['record_id']:continue
                if old_tokens == normalized:
                    similarity,match=1.0,'exact_tokens'
                else:
                    if not features:continue
                    old_values=set(np.frombuffer(old_features,dtype='<u8').tolist())
                    if min(len(features),len(old_values)) < THRESHOLD*max(len(features),len(old_values)):continue
                    if len(features & old_values)/len(features | old_values) < THRESHOLD:continue
                    # Hashes retrieve/filter only; final decision uses actual token tuples.
                    left,right=_shingles(json.loads(old_tokens)),_shingles(tokens)
                    similarity=len(left & right)/len(left | right)
                    if similarity < THRESHOLD:continue
                    match='jaccard_5grams'
                yield {'left':old_ref,'right':ref,'similarity':similarity,'match':match}
            if view['split'] != 'train':
                cursor=db.execute('INSERT INTO forms(kind,split,exact,ref,tokens,features) VALUES(?,?,?,?,?,?)',
                    (view['kind'],view['split'],exact,json.dumps(ref),normalized,np.array(sorted(features),dtype='<u8').tobytes()))
                db.executemany('INSERT INTO bands VALUES(?,?,?,?)',[(view['kind'],key,view['split'],cursor.lastrowid) for key in keys])
        db.commit()


def audit_bundle(bundle, output, benchmark_manifest, *, project_root=None):
    bundle,output,benchmark_manifest = map(Path,(bundle,output,benchmark_manifest))
    if output.exists():raise FileExistsError(output)
    root=Path(project_root or Path.cwd()).resolve()
    manifest_path=bundle/'manifest.json'
    manifest_hash=sha256_file(manifest_path)
    benchmark_hash=sha256_file(benchmark_manifest)
    manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
    if not isinstance(manifest.get('datasets'),dict) or not manifest['datasets']:raise ValueError('Dataset inventory missing')
    paths={}
    for name in manifest['datasets']:
        if any(c in name for c in ('/','\\',':')) or name in ('.','..'):raise ValueError('Unsafe dataset name')
        path=bundle/(name+'-training-ready.zip')
        if sha256_file(path) != manifest['build_stats'][name]['sha256']:raise ValueError('Source SHA256 mismatch: '+name)
        with zipfile.ZipFile(path) as archive:
            if sorted(archive.namelist())!=['test.jsonl','train.jsonl','validation.jsonl']:raise ValueError('Invalid or duplicate ZIP members')
        paths[name]=path
    benchmark_views,benchmark_files=[],[]
    benchmark_rows=json.loads(benchmark_manifest.read_text(encoding='utf-8'))
    if (not isinstance(benchmark_rows,list) or not benchmark_rows
            or any(not isinstance(r,dict) or not isinstance(r.get('file'),str) or not r['file'].strip() for r in benchmark_rows)):
        raise ValueError('Incomplete benchmark source inventory')
    files=sorted({r['file'] for r in benchmark_rows})
    for filename in files:
        path=root/filename
        if path.is_symlink() or not path.resolve().is_relative_to(root):raise ValueError('Unsafe benchmark path')
        raw_content=path.read_bytes()
        content=raw_content.decode('utf-8')
        benchmark_files.append({'path':filename,'sha256':hashlib.sha256(raw_content).hexdigest()})
        benchmark_views.append({'dataset':'benchmark','record_id':filename,'split':'benchmark','kind':'code','text':content})
    counters=Counter()
    observed=Counter()
    def views():
        yield from benchmark_views
        for split in ('test','validation','train'):
            for name,path in paths.items():
                with zipfile.ZipFile(path) as archive,archive.open(split+'.jsonl') as stream:
                    for raw in stream:
                        if not raw.strip():continue
                        row=json.loads(raw)
                        if row['split'] != split:raise ValueError('Wrong source split')
                        counters['records']+=1
                        observed[name,split]+=1
                        forms=record_views(name,row)
                        counters['views']+=len(forms)
                        yield from forms
                        if counters['records']%10000==0:print(json.dumps({'records_scanned':counters['records']}),flush=True)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.overlap-',dir=output.parent) as tmp:
        staging=Path(tmp)/'audit'; staging.mkdir()
        counts=Counter()
        with closing(sqlite3.connect(Path(tmp)/'pair-keys.sqlite')) as unique,(staging/'pairs.jsonl').open('x',encoding='utf-8') as stream:
            unique.execute('CREATE TABLE seen(key TEXT PRIMARY KEY)')
            for pair in detect_overlaps(views(),Path(tmp)/'index.sqlite'):
                key=json.dumps([[pair[s]['dataset'],pair[s]['record_id']] for s in ('left','right')])
                if unique.execute('INSERT OR IGNORE INTO seen VALUES(?)',(key,)).rowcount == 0:continue
                counts['pairs']+=1
                counts[pair['match']]+=1
                counts['benchmark_pairs']+=int(pair['left']['split']=='benchmark')
                stream.write(json.dumps(pair,ensure_ascii=False)+'\n')
            unique.commit()
        for name,details in manifest['datasets'].items():
            if sum(observed[name,s] for s in ('train','validation','test'))!=details.get('records'):raise ValueError('Declared record count mismatch')
            if any(observed[name,s]!=details.get('splits',{}).get(s) for s in ('train','validation','test')):raise ValueError('Declared split count mismatch')
        if sha256_file(manifest_path)!=manifest_hash or sha256_file(benchmark_manifest)!=benchmark_hash:raise ValueError('Audit provenance changed')
        for name,path in paths.items():
            if sha256_file(path)!=manifest['build_stats'][name]['sha256']:raise ValueError('Source SHA256 changed')
        for item in benchmark_files:
            if sha256_file(root/item['path'])!=item['sha256']:raise ValueError('Benchmark source changed')
        report={'status':'overlap_audit_complete','source_manifest_sha256':manifest_hash,
                'inventory_complete_for_project':set(paths)==EXPECTED_DATASETS,'datasets_scanned':sorted(paths),
                'benchmark_manifest_sha256':benchmark_hash,'benchmark_files':benchmark_files,
                'records_scanned':counters['records'],'views_scanned':counters['views'],
                'verified_cross_split_pairs':counts['pairs'],'matches':dict(counts),'training_approved':False,
                'method':{'exact':'Literal-preserving token sequence equality','near':'32 MinHash permutations, 8 bands of 4; actual 5-token-shingle Jaccard >= 0.90',
                          'seed':42,'candidate_caps':None,'boilerplate_removed':True},
                'limitations':['Approximate retrieval can miss near matches; no universal clearance.',
                               'Renamed identifiers, partial/embedded clones and source fork ancestry not resolved.',
                               'Benchmark scope is only whole source files referenced by the supplied manifest, not all external benchmarks.',
                               'Target correctness and semantic eligibility are not established.']}
        (staging/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        if output.exists():raise FileExistsError(output)
        staging.rename(output)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--benchmark-manifest',type=Path,default=Path('benchmarks/baseline_tasks.json'))
    args=parser.parse_args()
    manifest=json.loads((args.bundle/'manifest.json').read_text(encoding='utf-8'))
    if set(manifest.get('datasets',{}))!=EXPECTED_DATASETS:raise ValueError('Expected all eight project datasets')
    report=audit_bundle(args.bundle,args.output,args.benchmark_manifest)
    print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
