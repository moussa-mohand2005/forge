import hashlib
import json
import zipfile

import pytest


def fixture(tmp_path):
    source = tmp_path/'source'
    source.mkdir()
    rows = [{'record_id':rid,'split':split,'token_count':100,'prepared_for_training':True,
             'training_ready':False,
             'messages':[{'role':'system','content':'system'}, {'role':'user','content':'question '+rid},
                         {'role':'assistant','content':'answer '+rid}]} for rid,split in [('keep','train'),('uncertain','validation'),('reject','test')]]
    path = source/'demo-training-ready.zip'
    with zipfile.ZipFile(path,'w') as z:
        for r in rows:
            z.writestr(r['split']+'.jsonl',json.dumps(r)+'\n')
    manifest = {'training_policy':{'license_review_required':False},'datasets':{'demo':{'sources':[path.name]}},
                'build_stats':{'demo':{'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'archive':path.name}}}
    (source/'manifest.json').write_text(json.dumps(manifest))
    review = tmp_path/'review'
    review.mkdir()
    decisions = []
    for row,verdict in zip(rows,['accept','uncertain','reject']):
        decisions.append({'dataset':'demo','record_id':row['record_id'],'verdict':verdict,
                          'action':'keep' if verdict=='accept' else 'quarantine',
                          'reason':'sample evidence only', 'evidence':'answer '+row['record_id'],
                          'conversation_sha256':hashlib.sha256(json.dumps(row['messages'],ensure_ascii=False,sort_keys=True).encode()).hexdigest()})
    reconcile = {'source_manifest_sha256':hashlib.sha256((source/'manifest.json').read_bytes()).hexdigest(),
                 'records':[{'dataset':'demo','record_id':r['record_id'],'old_verdict':'uncertain','present_in_repaired_bundle':True} for r in rows]}
    (review/'reconciliation.json').write_text(json.dumps(reconcile))
    decision_path = review/'decisions.json'
    decision_path.write_text(json.dumps({'records':decisions}))
    return source,tmp_path/'output',decision_path


def test_only_reviewed_nonaccepted_samples_are_quarantined_with_full_recovery_record(tmp_path):
    source,output,decisions = fixture(tmp_path)
    original_bytes = (source/'demo-training-ready.zip').read_bytes()
    from training.apply_semantic_sample_decisions import apply_sample_decisions
    report = apply_sample_decisions(source,output,decisions)
    with zipfile.ZipFile(output/'demo-training-ready.zip') as z:
        kept = json.loads(z.read('train.jsonl'))
        assert kept['record_id'] == 'keep' and kept['training_ready'] is False
        assert z.read('validation.jsonl') == b'' and z.read('test.jsonl') == b''
    quarantined = [json.loads(raw) for raw in (output/'semantic-quarantine.jsonl').read_text().splitlines()]
    assert {r['record']['record_id'] for r in quarantined} == {'uncertain','reject'}
    assert {r['decision']['verdict'] for r in quarantined} == {'uncertain','reject'}
    assert report['quarantined_records'] == 2 and report['training_approved'] is False
    assert (source/'demo-training-ready.zip').read_bytes() == original_bytes


@pytest.mark.parametrize('mutation', ['missing_decision','duplicate_decision','unknown_id','wrong_conversation','wrong_action','missing_evidence'])
def test_incomplete_or_stale_decisions_fail_closed(tmp_path,mutation):
    source,output,path = fixture(tmp_path)
    data = json.loads(path.read_text())
    if mutation == 'missing_decision': data['records'].pop()
    if mutation == 'duplicate_decision': data['records'].append(dict(data['records'][0]))
    if mutation == 'unknown_id': data['records'][0]['record_id'] = 'unknown'
    if mutation == 'wrong_conversation': data['records'][0]['conversation_sha256'] = '0'*64
    if mutation == 'wrong_action': data['records'][1]['action'] = 'keep'
    if mutation == 'missing_evidence': data['records'][0]['evidence'] = 'not present in the reviewed record'
    path.write_text(json.dumps(data))
    from training.apply_semantic_sample_decisions import apply_sample_decisions
    with pytest.raises(ValueError):
        apply_sample_decisions(source,output,path)
    assert not (output/'semantic-resolution-report.json').exists()


def test_source_hash_binding_and_existing_output_are_enforced(tmp_path):
    source,output,path = fixture(tmp_path)
    from training.apply_semantic_sample_decisions import apply_sample_decisions
    output.mkdir()
    with pytest.raises(FileExistsError):
        apply_sample_decisions(source,output,path)
    output.rmdir()
    with (source/'demo-training-ready.zip').open('ab') as stream:
        stream.write(b'changed')
    with pytest.raises(ValueError,match='SHA256'):
        apply_sample_decisions(source,output,path)


@pytest.mark.parametrize('filename', ['decisions.json','reconciliation.json'])
def test_changed_review_during_processing_prevents_publication(tmp_path,monkeypatch,filename):
    source,output,path = fixture(tmp_path)
    import training.apply_semantic_sample_decisions as module
    original_verify = module.verify_bundle
    def changed_review(*args,**kwargs):
        result = original_verify(*args,**kwargs)
        (path.parent/filename).write_text('{"records":[]}')
        return result
    monkeypatch.setattr(module,'verify_bundle',changed_review)
    with pytest.raises(ValueError,match='review provenance'):
        module.apply_sample_decisions(source,output,path)
    assert not output.exists()


def test_failed_joint_audit_never_publishes_gate_ready_manifest(tmp_path,monkeypatch):
    source,output,path = fixture(tmp_path)
    import training.apply_semantic_sample_decisions as module
    monkeypatch.setattr(module,'audit_group_separation',lambda _: {'cross_split_keys':1})
    with pytest.raises(ValueError,match='split/token'):
        module.apply_sample_decisions(source,output,path)
    assert not output.exists()
