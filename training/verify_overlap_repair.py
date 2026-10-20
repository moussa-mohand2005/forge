"""Full independent accounting and protected-Test verification; no dataset execution."""
import argparse
import hashlib
import json
import zipfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from training.audit_pretraining_overlap import TOKEN,record_views
from training.verify_prepared_bundle import sha256_file

SPLITS=('train','validation','test')


def _digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def _rows(archive,split):
    with archive.open(split+'.jsonl') as stream:
        for raw in stream:
            if raw.strip():yield json.loads(raw)


def _repository(row):
    meta=row.get('metadata') or {}
    value=next((meta[k] for k in ('repository','repo','repository_url','proj','repo_url','project')
                if isinstance(meta.get(k),str) and meta[k].strip()),None)
    if value is None:return None
    value=value.strip().lower().replace('\\','/')
    if '://' in value:
        url=urlsplit(value)
        value=url.path.strip('/') if url.hostname in ('github.com','www.github.com') else (url.hostname or '')+'/'+url.path.strip('/')
    elif value.startswith('git@github.com:'):value=value[len('git@github.com:'):]
    return value.rstrip('/').removesuffix('.git').replace('/','-')


def verify_repair(source,output,audit,*,audit_lock=None):
    source,output,audit=map(Path,(source,output,audit))
    lock_path=Path(audit_lock) if audit_lock else Path(__file__).with_name('overlap-audit-20261012.lock.json')
    lock_raw=lock_path.read_bytes();lock=json.loads(lock_raw)
    old=json.loads((source/'manifest.json').read_bytes())
    new=json.loads((output/'manifest.json').read_bytes())
    report=json.loads((output/'overlap-repair-report.json').read_bytes())
    assert set(old['datasets'])==set(new['datasets'])
    assert sha256_file(source/'manifest.json')==report['source_manifest_sha256']==lock['source_manifest_sha256']
    assert sha256_file(output/'manifest.json')==report['manifest_sha256']
    assert report['audit_sha256']==lock['files']
    for filename,digest in lock['files'].items():assert sha256_file(audit/filename)==digest
    qpath=output/'quarantine.jsonl';qhash=sha256_file(qpath)
    excluded={}
    with qpath.open(encoding='utf-8') as stream:
        for raw in stream:
            item=json.loads(raw);row=item['record'];key=(item['dataset'],row['record_id'])
            assert key not in excluded and row['split']!='test'
            assert _digest(row)==item['source_row_sha256']
            excluded[key]=item['source_row_sha256']
    pairs=[json.loads(line) for line in (audit/'pairs.jsonl').read_bytes().splitlines() if line.strip()]
    involved={(p[s]['dataset'],p[s]['record_id']) for p in pairs for s in ('left','right')}
    retained_involved=set();found=set();repo_splits={};exact_splits={};results={}
    for name in old['datasets']:
        filename=name+'-training-ready.zip'
        assert sha256_file(source/filename)==old['build_stats'][name]['sha256']
        assert sha256_file(output/filename)==new['build_stats'][name]['sha256']
        counts=Counter()
        with zipfile.ZipFile(source/filename) as before,zipfile.ZipFile(output/filename) as after:
            assert sorted(before.namelist())==sorted(after.namelist())==['test.jsonl','train.jsonl','validation.jsonl']
            assert before.testzip() is None and after.testzip() is None
            for split in SPLITS:
                emitted=iter(_rows(after,split))
                for row in _rows(before,split):
                    counts['source']+=1;key=(name,row['record_id'])
                    if key in excluded:
                        assert split!='test' and _digest(row)==excluded[key]
                        counts['excluded']+=1;found.add(key)
                        continue
                    assert next(emitted,None)==row,('Retained source mismatch',name,row['record_id'])
                    counts['retained']+=1;counts[split]+=1
                    assert type(row['token_count']) is int and 0<=row['token_count']<=2048
                    if split=='train':
                        assert row.get('training_ready') is True
                        if 'semantic_review' in row:
                            assert isinstance(row['semantic_review'],str) and row['semantic_review'].strip().lower() in ('accept','accepted','approved','verified')
                    if key in involved:retained_involved.add(key)
                    repo=_repository(row)
                    if repo:
                        assert repo not in repo_splits or repo_splits[repo]==split,('Global repository overlap',repo)
                        repo_splits[repo]=split
                    for view in record_views(name,row):
                        tokens=TOKEN.findall(view['text'])
                        if tokens:
                            fingerprint=(view['kind'],_digest(tokens))
                            assert fingerprint not in exact_splits or exact_splits[fingerprint]==split,('Normalized exact overlap',key)
                            exact_splits[fingerprint]=split
                assert next(emitted,None) is None
                assert counts[split]==new['datasets'][name]['splits'][split]
                if split=='test':assert counts[split]==old['datasets'][name]['splits'][split]
        assert counts['source']==counts['retained']+counts['excluded']==old['datasets'][name]['records']
        assert counts['retained']==report['datasets'][name]['retained']
        results[name]=dict(counts)
        print(json.dumps({'verified':name,**counts}),flush=True)
    assert found==set(excluded)
    assert not any(all((p[s]['dataset'],p[s]['record_id']) in retained_involved for s in ('left','right')) for p in pairs)
    assert sum(d['retained'] for d in results.values())==report['retained_records']
    assert sum(d.get('excluded',0) for d in results.values())==report['excluded_records']
    assert sha256_file(qpath)==qhash and lock_path.read_bytes()==lock_raw
    assert sha256_file(source/'manifest.json')==report['source_manifest_sha256']
    for name in old['datasets']:
        assert sha256_file(source/(name+'-training-ready.zip'))==old['build_stats'][name]['sha256']
    result={'verified':True,'datasets':results,'all_test_rows_unchanged':True,'all_retained_records_equal_source':True,
            'quarantine_source_canonical_json_sha256_equal':True,'quarantine_sha256':qhash,
            'trusted_audit_lock_sha256':hashlib.sha256(lock_raw).hexdigest(),
            'known_audited_pairs_remaining':0,'global_repository_cross_split_conflicts':0,
            'normalized_exact_projection_cross_split_conflicts':0,'source_archives_unchanged':True,'training_approved':False,
            'limits':'Known-edge closure and exact projections only; no new fuzzy retrieval, fork ancestry or semantic/executable approval.'}
    with (output/'independent-verification.json').open('x',encoding='utf-8') as stream:json.dump(result,stream,ensure_ascii=False,indent=2)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path);parser.add_argument('output',type=Path);parser.add_argument('audit',type=Path)
    args=parser.parse_args();verify_repair(args.source,args.output,args.audit)
