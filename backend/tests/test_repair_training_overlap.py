import hashlib
import json
import zipfile

import pytest


def trust_audit(source,audit):
    data={'source_manifest_sha256':hashlib.sha256((source/'manifest.json').read_bytes()).hexdigest(),
          'files':{n:hashlib.sha256((audit/n).read_bytes()).hexdigest() for n in ('report.json','pairs.jsonl')}}
    (source.parent/'trusted-audit.json').write_text(json.dumps(data))


def fixture(tmp_path):
    source=tmp_path/'source';source.mkdir()
    rows=[]
    for rid,split,repo,code,ready in [
        ('held','test','owner/held','return x + 1',True),
        ('bridge','validation','owner/bridge','return x + 1',True),
        ('train','train','owner/train','return  x + 1',True),
        ('related','train','owner/bridge','return different()',True),
        ('keep','train','owner/safe','return safe()',True),
        ('pending','train','owner/pending','return pending()',False),
    ]:
        rows.append({'record_id':rid,'split':split,'training_ready':ready,'prepared_for_training':True,'token_count':100,
                     'metadata':{'repository':repo},'messages':[{'role':'system','content':'system'},
                     {'role':'user','content':'Write documentation.\n\nFunction code:\n'+code},
                     {'role':'assistant','content':'target '+rid}]})
    archive=source/'documentation-training-ready.zip'
    counts={s:sum(r['split']==s for r in rows) for s in ('train','validation','test')}
    with zipfile.ZipFile(archive,'w') as z:
        for s in counts:z.writestr(s+'.jsonl',''.join(json.dumps(r)+'\n' for r in rows if r['split']==s))
    manifest={'datasets':{'documentation':{'records':len(rows),'splits':counts}},
              'training_policy':{'license_review_required':False},
              'build_stats':{'documentation':{'archive':archive.name,'sha256':hashlib.sha256(archive.read_bytes()).hexdigest()}}}
    (source/'manifest.json').write_text(json.dumps(manifest))
    audit=tmp_path/'audit';audit.mkdir()
    pairs=[]
    for left,right in [('held','bridge'),('bridge','train')]:
        def ref(rid):return {'dataset':'documentation','record_id':rid,'split':next(r['split'] for r in rows if r['record_id']==rid),'kind':'code'}
        pairs.append({'left':ref(left),'right':ref(right),'match':'exact_tokens','similarity':1.0})
    (audit/'pairs.jsonl').write_text(''.join(json.dumps(p)+'\n' for p in pairs))
    (audit/'report.json').write_text(json.dumps({'status':'overlap_audit_complete',
        'source_manifest_sha256':hashlib.sha256((source/'manifest.json').read_bytes()).hexdigest(),
        'records_scanned':len(rows),'verified_cross_split_pairs':2,'benchmark_files':[],
        'limitations':['Approximate retrieval can miss matches.']}))
    trust_audit(source,audit)
    return source,audit,tmp_path/'output',rows


def test_connected_overlap_and_repository_closure_preserve_test_and_full_rows(tmp_path):
    from training.repair_training_overlap import derive_bundle
    from training.repair_dataset_blockers import iter_archive
    source,audit,out,rows=fixture(tmp_path)
    before=(source/'documentation-training-ready.zip').read_bytes()
    report=derive_bundle(source,audit,out,audit_lock=source.parent/'trusted-audit.json')
    kept=list(iter_archive(out/'documentation-training-ready.zip'))
    assert {r['record_id'] for r in kept}=={'held','keep'}
    assert all(r==next(s for s in rows if s['record_id']==r['record_id']) for r in kept)
    quarantine=[json.loads(raw) for raw in (out/'quarantine.jsonl').read_text().splitlines()]
    assert {q['record']['record_id'] for q in quarantine}=={'bridge','train','related','pending'}
    assert all(q['record']==next(s for s in rows if s['record_id']==q['record']['record_id']) for q in quarantine)
    assert report['known_audited_pairs_remaining']==0
    assert report['test_records_removed']==0 and report['training_approved'] is False
    assert before==(source/'documentation-training-ready.zip').read_bytes()


@pytest.mark.parametrize('bad',['source_hash','missing_id','wrong_split','false_similarity','pair_count'])
def test_stale_or_incorrect_overlap_evidence_fails_before_publication(tmp_path,bad):
    from training.repair_training_overlap import derive_bundle
    source,audit,out,_=fixture(tmp_path)
    report=json.loads((audit/'report.json').read_text())
    pairs=[json.loads(raw) for raw in (audit/'pairs.jsonl').read_text().splitlines()]
    if bad=='source_hash':report['source_manifest_sha256']='0'*64
    if bad=='missing_id':pairs[0]['left']['record_id']='absent'
    if bad=='wrong_split':pairs[0]['left']['split']='train'
    if bad=='false_similarity':pairs[0]['right']['record_id']='keep';pairs[0]['right']['split']='train'
    if bad=='pair_count':report['verified_cross_split_pairs']=3
    (audit/'report.json').write_text(json.dumps(report))
    (audit/'pairs.jsonl').write_text(''.join(json.dumps(p)+'\n' for p in pairs))
    with pytest.raises(ValueError):derive_bundle(source,audit,out,audit_lock=source.parent/'trusted-audit.json')
    assert not out.exists()


def test_existing_output_and_changed_audit_never_publish_partial_ready_bundle(tmp_path,monkeypatch):
    import training.repair_training_overlap as module
    source,audit,out,_=fixture(tmp_path)
    out.mkdir()
    with pytest.raises(FileExistsError):module.derive_bundle(source,audit,out,audit_lock=source.parent/'trusted-audit.json')
    out.rmdir()
    original=module.verify_bundle
    def changed(*args,**kwargs):
        result=original(*args,**kwargs)
        (audit/'pairs.jsonl').write_text('')
        return result
    monkeypatch.setattr(module,'verify_bundle',changed)
    with pytest.raises(ValueError,match='provenance changed'):module.derive_bundle(source,audit,out,audit_lock=source.parent/'trusted-audit.json')
    assert not out.exists()


def test_unapproved_heldout_rows_are_preserved_but_not_security_ground_truth(tmp_path):
    from training.repair_training_overlap import derive_bundle
    from training.repair_dataset_blockers import iter_archive
    source,audit,out,rows=fixture(tmp_path)
    archive=source/'documentation-training-ready.zip'
    rows[0]['training_ready']=False;rows[0]['semantic_review']='pending'
    with zipfile.ZipFile(archive,'w') as z:
        for s in ('train','validation','test'):z.writestr(s+'.jsonl',''.join(json.dumps(r)+'\n' for r in rows if r['split']==s))
    manifest=json.loads((source/'manifest.json').read_text());manifest['build_stats']['documentation']['sha256']=hashlib.sha256(archive.read_bytes()).hexdigest()
    (source/'manifest.json').write_text(json.dumps(manifest))
    report=json.loads((audit/'report.json').read_text());report['source_manifest_sha256']=hashlib.sha256((source/'manifest.json').read_bytes()).hexdigest()
    (audit/'report.json').write_text(json.dumps(report))
    trust_audit(source,audit)
    derive_bundle(source,audit,out,audit_lock=source.parent/'trusted-audit.json')
    held=next(r for r in iter_archive(out/'documentation-training-ready.zip') if r['split']=='test')
    assert held['training_ready'] is False and held['semantic_review']=='pending'


@pytest.mark.parametrize('status',['pending','unknown','Pending','rejected',None])
def test_explicit_unapproved_status_cannot_enter_training(status):
    from training.eligibility import eligible_for_training
    assert eligible_for_training({'training_ready':True,'semantic_review':status}) is False


def test_removed_pair_cannot_be_hidden_by_updating_report_count(tmp_path):
    from training.repair_training_overlap import derive_bundle
    source,audit,out,_=fixture(tmp_path)
    pairs=(audit/'pairs.jsonl').read_text().splitlines()
    (audit/'pairs.jsonl').write_text(pairs[0]+'\n')
    report=json.loads((audit/'report.json').read_text());report['verified_cross_split_pairs']=1
    (audit/'report.json').write_text(json.dumps(report))
    with pytest.raises(ValueError,match='trusted audit'):
        derive_bundle(source,audit,out,audit_lock=source.parent/'trusted-audit.json')
    assert not out.exists()


@pytest.mark.parametrize('field',['repo_url','project'])
def test_global_repository_aliases_cannot_survive_in_lower_split(tmp_path,field):
    from training.repair_training_overlap import derive_bundle
    from training.repair_dataset_blockers import iter_archive
    source,audit,out,rows=fixture(tmp_path)
    rows[4]['metadata']={field:'https://github.com/owner/held.git'}
    path=source/'documentation-training-ready.zip'
    with zipfile.ZipFile(path,'w') as z:
        for s in ('train','validation','test'):z.writestr(s+'.jsonl',''.join(json.dumps(r)+'\n' for r in rows if r['split']==s))
    manifest=json.loads((source/'manifest.json').read_text());manifest['build_stats']['documentation']['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    (source/'manifest.json').write_text(json.dumps(manifest))
    report=json.loads((audit/'report.json').read_text());report['source_manifest_sha256']=hashlib.sha256((source/'manifest.json').read_bytes()).hexdigest()
    (audit/'report.json').write_text(json.dumps(report));trust_audit(source,audit)
    derive_bundle(source,audit,out,audit_lock=source.parent/'trusted-audit.json')
    assert {r['record_id'] for r in iter_archive(out/'documentation-training-ready.zip')}=={'held'}
