"""Recoverably exclude lower-priority connected overlap groups and unapproved Train rows.

Preserve all Test rows, full targets, metadata, IDs and original splits. Held-out
pending rows remain pending, not validated security ground truth. No training.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

from training.audit_pretraining_overlap import TOKEN, record_views, _shingles
from training.eligibility import eligible_for_training
from training.repair_dataset_blockers import Groups, grouping_keys, iter_archive, repository_key, audit_group_separation
from training.validate_training_gate import validate_manifest
from training.verify_prepared_bundle import sha256_file, verify_bundle

SPLITS=('train','validation','test')
PRIORITY={s:i for i,s in enumerate(SPLITS)}


def _node(name,rid):
    return 'record:'+json.dumps([name,rid],separators=(',',':'))


def _keys(name,row):
    metadata=row.get('metadata') or {}
    value=next((metadata[k] for k in ('repository','repo','repository_url','proj','repo_url','project')
                if isinstance(metadata.get(k),str) and metadata[k].strip()),None)
    normalized={**metadata,'repository':value} if value else metadata
    keys=[_node(name,row['record_id']),*grouping_keys(name,{**row,'metadata':normalized})]
    if value:
        # Conservative owner/repo vs owner-repo aliases across all source tasks.
        keys.append('global:repo:'+repository_key({'repository':value},review=True))
    return keys


def _json_bytes(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')


def derive_bundle(source,audit,output,*,audit_lock=None):
    source,audit,output=map(Path,(source,audit,output))
    if output.exists():raise FileExistsError(output)
    manifest_path=source/'manifest.json'
    manifest_raw=manifest_path.read_bytes();manifest_hash=hashlib.sha256(manifest_raw).hexdigest()
    manifest=json.loads(manifest_raw)
    report_raw=(audit/'report.json').read_bytes();pairs_raw=(audit/'pairs.jsonl').read_bytes()
    evidence_hashes={'report.json':hashlib.sha256(report_raw).hexdigest(),'pairs.jsonl':hashlib.sha256(pairs_raw).hexdigest()}
    lock_path=Path(audit_lock) if audit_lock is not None else Path(__file__).with_name('overlap-audit-20261012.lock.json')
    lock_raw=lock_path.read_bytes();lock_hash=hashlib.sha256(lock_raw).hexdigest()
    lock=json.loads(lock_raw)
    if lock.get('source_manifest_sha256')!=manifest_hash or lock.get('files')!=evidence_hashes:
        raise ValueError('Evidence differs from independently trusted audit lock')
    evidence=json.loads(report_raw)
    pairs=[json.loads(raw) for raw in pairs_raw.splitlines() if raw.strip()]
    if (evidence.get('status')!='overlap_audit_complete' or evidence.get('source_manifest_sha256')!=manifest_hash
            or len(pairs)!=evidence.get('verified_cross_split_pairs')):raise ValueError('Stale/incomplete overlap audit')
    paths={}
    for name in manifest['datasets']:
        if any(c in name for c in ('/','\\',':')) or name in ('.','..'):raise ValueError('Unsafe dataset name')
        path=source/(name+'-training-ready.zip')
        if sha256_file(path)!=manifest['build_stats'][name]['sha256']:raise ValueError('Source SHA256 mismatch')
        paths[name]=path
    if not paths:raise ValueError('Missing source inventory')
    involved=set()
    pair_keys=set()
    for pair in pairs:
        left,right=pair['left'],pair['right']
        if (left.get('dataset') not in paths or right.get('dataset') not in paths
                or left.get('split') not in PRIORITY or right.get('split') not in PRIORITY
                or PRIORITY[left['split']]<=PRIORITY[right['split']]
                or left.get('kind')!=right.get('kind')):raise ValueError('Invalid pair reference/order or benchmark conflict requiring separate review')
        key=tuple((pair[s]['dataset'],pair[s]['record_id']) for s in ('left','right'))
        if key in pair_keys:raise ValueError('Duplicate pair evidence')
        pair_keys.add(key);involved.update(key)
    groups=Groups();reviewed={};observed=Counter();source_train_eligible=Counter()
    for name,path in paths.items():
        ids=set()
        for row in iter_archive(path):
            rid=row['record_id']
            if rid in ids:raise ValueError('Duplicate source record ID')
            ids.add(rid);observed[name,row['split']]+=1
            source_train_eligible[name]+=int(row['split']=='train' and eligible_for_training(row))
            groups.add(_keys(name,row),row['split'])
            if (name,rid) in involved:reviewed[name,rid]=row
        details=manifest['datasets'][name]
        if (sum(observed[name,s] for s in SPLITS)!=details.get('records')
                or any(observed[name,s]!=details.get('splits',{}).get(s) for s in SPLITS)):
            raise ValueError('Source count mismatch')
        print(json.dumps({'planned':name,'source_records':len(ids)}),flush=True)
    if sum(observed.values())!=evidence.get('records_scanned') or set(reviewed)!=involved:
        raise ValueError('Missing audited IDs or incomplete source scan')
    # Verify every recorded edge against current source text, not just report totals.
    for pair in pairs:
        texts=[]
        for side in ('left','right'):
            ref=pair[side];row=reviewed[ref['dataset'],ref['record_id']]
            if row['split']!=ref['split']:raise ValueError('Pair split mismatch')
            candidates={v['kind']:v['text'] for v in record_views(ref['dataset'],row)}
            if ref['kind'] not in candidates:raise ValueError('Unknown pair projection')
            texts.append(TOKEN.findall(candidates[ref['kind']]))
        if pair.get('match')=='exact_tokens':
            if texts[0]!=texts[1] or not texts[0]:raise ValueError('False exact pair')
            score=1.0
        elif pair.get('match')=='jaccard_5grams':
            left,right=map(_shingles,texts)
            score=len(left&right)/len(left|right) if left and right else 0.0
            if score<.9:raise ValueError('False near pair')
        else:raise ValueError('Unknown pair metric')
        if type(pair.get('similarity')) not in (int,float) or abs(score-pair['similarity'])>1e-12:
            raise ValueError('Pair similarity mismatch')
        groups.add([_node(pair[s]['dataset'],pair[s]['record_id']) for s in ('left','right')],pair['left']['split'])
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.overlap-repair-',dir=output.parent) as work:
        stage=Path(work)/'bundle';stage.mkdir()
        stats={};retained_involved=set();removed_test=0
        with (stage/'quarantine.jsonl').open('x',encoding='utf-8') as quarantine:
            for name,path in paths.items():
                item={'source':sum(observed[name,s] for s in SPLITS),'retained':0,'excluded':0,'reasons':Counter(),
                      'splits':Counter({s:0 for s in SPLITS})};stats[name]=item
                split_paths={s:Path(work)/(s+'.jsonl') for s in SPLITS}
                handles={s:p.open('w',encoding='utf-8') for s,p in split_paths.items()}
                try:
                    for row in iter_archive(path):
                        chosen=groups.chosen_split(_keys(name,row))
                        reason=('connected_group_heldout_conflict' if PRIORITY[row['split']]<PRIORITY[chosen]
                                else 'source_training_approval_pending' if row['split']=='train' and not eligible_for_training(row) else None)
                        if reason:
                            if row['split']=='test':raise ValueError('Refusing to remove protected Test row')
                            quarantine.write(json.dumps({'dataset':name,'reason':reason,'protected_group_split':chosen,
                                                        'source_row_sha256':hashlib.sha256(_json_bytes(row)).hexdigest(),'record':row},ensure_ascii=False)+'\n')
                            item['excluded']+=1;item['reasons'][reason]+=1
                        else:
                            handles[row['split']].write(json.dumps(row,ensure_ascii=False)+'\n')
                            item['retained']+=1;item['splits'][row['split']]+=1
                            if (name,row['record_id']) in involved:retained_involved.add((name,row['record_id']))
                finally:
                    for handle in handles.values():handle.close()
                if item['retained']+item['excluded']!=item['source'] or item['splits']['test']!=observed[name,'test']:
                    raise ValueError('Source/output accounting mismatch')
                with zipfile.ZipFile(stage/(name+'-training-ready.zip'),'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
                    for s,path in split_paths.items():z.write(path,arcname=s+'.jsonl')
                print(json.dumps({'derived':name,**item}),flush=True)
        remaining=sum(all(key in retained_involved for key in pair) for pair in pair_keys)
        if remaining:raise ValueError('Known audited pair still crosses splits')
        derived=verify_bundle(manifest_path,stage)
        derived['scope']='Known overlap-group conflicts removed; pending Train rows excluded; held-out pending flags preserved. Not corpus-wide semantic approval.'
        (stage/'manifest.json').write_text(json.dumps(derived,ensure_ascii=False,indent=2),encoding='utf-8')
        separation=audit_group_separation(stage)
        global_seen={}
        for name in paths:
            for row in iter_archive(stage/(name+'-training-ready.zip')):
                for key in _keys(name,row):
                    if key.startswith('global:repo:'):
                        if key in global_seen and global_seen[key]!=row['split']:
                            raise ValueError('Global repository split conflict')
                        global_seen[key]=row['split']
        gate=validate_manifest(stage/'manifest.json')
        if separation['cross_split_keys'] or not gate['ready']:raise ValueError('Derived split/token gate failure')
        if sha256_file(manifest_path)!=manifest_hash:raise ValueError('Source provenance changed')
        for name,path in paths.items():
            if sha256_file(path)!=manifest['build_stats'][name]['sha256']:raise ValueError('Source archive provenance changed')
        for name,value in evidence_hashes.items():
            if sha256_file(audit/name)!=value:raise ValueError('Audit provenance changed')
        if sha256_file(lock_path)!=lock_hash:raise ValueError('Trusted audit lock provenance changed')
        report={'status':'known_overlap_repaired_semantics_pending','source_manifest_sha256':manifest_hash,
                'manifest_sha256':sha256_file(stage/'manifest.json'),'audit_sha256':evidence_hashes,
                'trusted_audit_lock_sha256':lock_hash,
                'audited_pairs_verified':len(pairs),'known_audited_pairs_remaining':remaining,
                'retained_records':sum(s['retained'] for s in stats.values()),'excluded_records':sum(s['excluded'] for s in stats.values()),
                'datasets':stats,'test_records_removed':removed_test,'targets_or_splits_modified':False,'source_archives_unchanged':True,
                'training_approved':False,'heldout_pending_is_security_ground_truth':False,
                'tasks_without_eligible_train':[n for n,s in stats.items() if not s['splits']['train']],
                'limits':['Only discovered/verified overlap edges plus known repository/provenance closure; no universal fuzzy recall or fork ancestry claim.',
                          'Pending held-out rows remain for provenance, not validated security scoring. Baseline and final balancing are not completed.']}
        for filename,data in [('overlap-repair-report.json',report),('group-separation.json',separation),('gate-validation.json',gate),
                              ('semantic-readiness.json',{'training_approved':False,'known_audited_pairs_remaining':0,
                                                          'remaining':['Broader clone/fork/benchmark coverage','Final task/language balance','Frozen real baseline and scoring','GPU environment preflight']})]:
            (stage/filename).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        if output.exists():raise FileExistsError(output)
        stage.rename(output)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path);parser.add_argument('audit',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args();report=derive_bundle(args.source,args.audit,args.output)
    print(json.dumps({'retained':report['retained_records'],'excluded':report['excluded_records'],
                      'known_pairs_remaining':report['known_audited_pairs_remaining'],'training_approved':False}))
