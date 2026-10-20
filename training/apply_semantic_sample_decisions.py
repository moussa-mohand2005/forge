"""Apply explicit sampled-pair keep/quarantine decisions to an immutable bundle.

No target edits, label invention or corpus-wide semantic approval. Uncertain
records are recoverably quarantined, not reclassified as proven wrong.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

from training.repair_dataset_blockers import audit_group_separation, digest, iter_archive
from training.validate_training_gate import validate_manifest
from training.verify_prepared_bundle import sha256_file, verify_bundle

SPLITS = ('train', 'validation', 'test')


def apply_sample_decisions(source_dir: Path, output_dir: Path, decisions_path: Path, *, max_tokens=2048):
    if output_dir.exists():
        raise FileExistsError(f'Refusing to overwrite {output_dir}')
    output_dir.parent.mkdir(parents=True,exist_ok=True)
    # Only publish a complete, verified bundle; failures leave no usable manifest.
    with tempfile.TemporaryDirectory(prefix='.semantic-staging-',dir=output_dir.parent) as work:
        staging = Path(work)/'bundle'
        report = _apply_sample_decisions(source_dir,staging,decisions_path,max_tokens=max_tokens)
        if output_dir.exists():
            raise FileExistsError(f'Refusing to overwrite {output_dir}')
        staging.rename(output_dir)
        return report


def _apply_sample_decisions(source_dir: Path, output_dir: Path, decisions_path: Path, *, max_tokens=2048):
    reconciliation_path = decisions_path.parent/'reconciliation.json'
    reconciliation_bytes = reconciliation_path.read_bytes()
    decisions_bytes = decisions_path.read_bytes()
    reconciliation_hash = hashlib.sha256(reconciliation_bytes).hexdigest()
    decisions_hash = hashlib.sha256(decisions_bytes).hexdigest()
    reconciliation = json.loads(reconciliation_bytes)
    source_manifest = source_dir/'manifest.json'
    source_hash = sha256_file(source_manifest)
    if source_hash != reconciliation['source_manifest_sha256']:
        raise ValueError('Source manifest SHA256 differs from reviewed bundle')
    manifest = json.loads(source_manifest.read_text(encoding='utf-8'))
    expected = {(r['dataset'],r['record_id']) for r in reconciliation['records']
                if r['present_in_repaired_bundle'] and r['old_verdict'] != 'accept'}
    raw_decisions = json.loads(decisions_bytes)['records']
    decisions = {}
    for decision in raw_decisions:
        key = (decision['dataset'],decision['record_id'])
        if key in decisions:
            raise ValueError('Duplicate sample decision')
        if (decision.get('verdict') not in ('accept','reject','uncertain')
                or decision.get('action') != ('keep' if decision['verdict'] == 'accept' else 'quarantine')
                or not isinstance(decision.get('reason'),str) or not decision['reason'].strip()
                or not isinstance(decision.get('evidence'),str) or not decision['evidence'].strip()):
            raise ValueError('Invalid decision/action/reason/evidence')
        decisions[key] = decision
    if set(decisions) != expected:
        raise ValueError('Sample decision coverage mismatch')
    paths = {}
    for name in manifest['datasets']:
        if any(c in name for c in ('/','\\',':')) or name in ('.','..'):
            raise ValueError('Unsafe dataset name')
        path = source_dir/(name+'-training-ready.zip')
        if sha256_file(path) != manifest['build_stats'][name]['sha256']:
            raise ValueError(f'Source archive SHA256 mismatch: {name}')
        paths[name] = path
    # Validate all decisions against actual current conversations BEFORE writing.
    found = set()
    source_counts = Counter()
    for name,path in paths.items():
        for row in iter_archive(path):
            source_counts[name] += 1
            key = (name,row['record_id'])
            if key in decisions:
                if key in found:
                    raise ValueError('Duplicate source record ID')
                decision = decisions[key]
                actual = digest(json.dumps(row['messages'],ensure_ascii=False,sort_keys=True))
                if actual != decision.get('conversation_sha256'):
                    raise ValueError('Stale conversation SHA256 in sample decision')
                evidence_text = '\n'.join(m['content'] for m in row['messages'])
                if decision['evidence'] not in evidence_text:
                    raise ValueError('Decision evidence absent from current messages')
                found.add(key)
    if found != expected:
        raise ValueError('Reviewed record absent from source bundle')
    output_dir.mkdir(parents=True)
    stats, quarantined = {}, set()
    with (output_dir/'semantic-quarantine.jsonl').open('x',encoding='utf-8') as quarantine:
        for name,path in paths.items():
            target = output_dir/(name+'-training-ready.zip')
            affected = any(k[0] == name and d['action'] == 'quarantine' for k,d in decisions.items())
            item = {'source_records':source_counts[name], 'retained':0, 'quarantined':0,
                    'quarantine_verdicts':Counter()}
            stats[name] = item
            if not affected:
                shutil.copy2(path,target)
                item['retained'] = source_counts[name]
            else:
                with tempfile.TemporaryDirectory(prefix='semantic-',dir=output_dir) as work:
                    handles = {s:(Path(work)/(s+'.jsonl')).open('w',encoding='utf-8') for s in SPLITS}
                    try:
                        for row in iter_archive(path):
                            key = (name,row['record_id'])
                            decision = decisions.get(key)
                            if decision and decision['action'] == 'quarantine':
                                quarantine.write(json.dumps({'dataset':name,'decision':decision,'record':row},ensure_ascii=False)+'\n')
                                item['quarantined'] += 1
                                item['quarantine_verdicts'][decision['verdict']] += 1
                                quarantined.add(key)
                            else:
                                handles[row['split']].write(json.dumps(row,ensure_ascii=False)+'\n')
                                item['retained'] += 1
                    finally:
                        for handle in handles.values():
                            handle.close()
                    with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
                        for split in SPLITS:
                            z.write(Path(work)/(split+'.jsonl'),arcname=split+'.jsonl')
            if item['retained']+item['quarantined'] != source_counts[name]:
                raise ValueError('Record accounting mismatch')
            print(json.dumps({'processed':name, **item}),flush=True)
    expected_quarantines = {key for key,d in decisions.items() if d['action'] == 'quarantine'}
    if quarantined != expected_quarantines:
        raise ValueError('Quarantine coverage mismatch')
    derived = verify_bundle(source_manifest,output_dir,max_tokens=max_tokens)
    derived['scope'] = 'Sampled-pair decisions applied; token/schema verified; unreviewed corpus not semantically approved.'
    with (output_dir/'manifest.json').open('x',encoding='utf-8') as stream:
        json.dump(derived,stream,ensure_ascii=False,indent=2)
    separation = audit_group_separation(output_dir)
    gate = validate_manifest(output_dir/'manifest.json',max_tokens=max_tokens)
    if separation['cross_split_keys'] or not gate['ready']:
        raise ValueError('Derived bundle fails split/token gate')
    if sha256_file(source_manifest) != source_hash:
        raise ValueError('Source manifest changed')
    for name,path in paths.items():
        if sha256_file(path) != manifest['build_stats'][name]['sha256']:
            raise ValueError(f'Source archive SHA256 changed: {name}')
    verdicts = Counter(d['verdict'] for d in decisions.values())
    if sha256_file(decisions_path) != decisions_hash or sha256_file(reconciliation_path) != reconciliation_hash:
        raise ValueError('Changed review provenance during processing')
    report = {'status':'sample_decisions_applied_corpus_review_pending','training_approved':False,
              'source_manifest_sha256':source_hash,'manifest_sha256':sha256_file(output_dir/'manifest.json'),
              'decisions_sha256':decisions_hash,'reconciliation_sha256':reconciliation_hash,
              'reviewed_current_candidates':len(decisions),'current_sample_verdicts':dict(verdicts),
              'quarantined_records':len(quarantined),'retained_records':sum(d['retained'] for d in stats.values()),
              'datasets':stats,'source_archives_unchanged':True,'targets_or_splits_modified':False,
              'uncertain_means_incorrect':False,'scope':'Specific historical sampled pairs only; no corpus-wide accuracy estimate.',
              'remaining':['CVE association review beyond the sampled pairs','Near-duplicates/forks and benchmark contamination',
                           'Task/language balance','Baseline/training/evaluation on the same derived bundle']}
    for filename,data in [('semantic-resolution-report.json',report),('group-separation.json',separation),('gate-validation.json',gate),
                          ('semantic-readiness.json',{'training_approved':False,'sample_decisions_applied':True,
                                                      'unreviewed_corpus_semantically_approved':False,'remaining':report['remaining']})]:
        with (output_dir/filename).open('x',encoding='utf-8') as stream:
            json.dump(data,stream,ensure_ascii=False,indent=2)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source_dir',type=Path)
    parser.add_argument('output_dir',type=Path)
    parser.add_argument('decisions',type=Path)
    args = parser.parse_args()
    report = apply_sample_decisions(args.source_dir,args.output_dir,args.decisions)
    print(json.dumps({'retained':report['retained_records'],'quarantined':report['quarantined_records'],'training_approved':False}))


if __name__ == '__main__':
    main()
