import hashlib
import json
import zipfile

import pytest


def view(rid,split,text,dataset='a',kind='code'):
    return {'dataset':dataset,'record_id':rid,'split':split,'kind':kind,'text':text}


def test_cross_source_code_and_short_exact_matches_are_not_missed(tmp_path):
    from training.audit_pretraining_overlap import detect_overlaps
    rows = [view('held','test','return x + 1'),view('train','train','return  x+1','b')]
    pairs = list(detect_overlaps(rows,tmp_path/'index.sqlite'))
    assert len(pairs)==1
    assert pairs[0]['left']['record_id']=='held'
    assert pairs[0]['right']['record_id']=='train'
    assert pairs[0]['similarity']==1.0 and pairs[0]['match']=='exact_tokens'


def test_string_literal_spaces_and_unrelated_code_do_not_match(tmp_path):
    from training.audit_pretraining_overlap import detect_overlaps
    rows = [view('test','test','return "a b"'),view('train','train','return "a  b"'),
            view('other','train','throw Error("unrelated")'),view('empty','train','')]
    assert list(detect_overlaps(rows,tmp_path/'index.sqlite'))==[]


def test_high_jaccard_match_is_confirmed_but_same_split_is_not_reported(tmp_path):
    from training.audit_pretraining_overlap import detect_overlaps
    text=' '.join('name'+str(i) for i in range(100))
    rows=[view('test','test',text),view('val','validation',text+' suffix'),
          view('same','validation',text+' suffix')]
    pairs=list(detect_overlaps(rows,tmp_path/'index.sqlite'))
    assert {(p['left']['record_id'],p['right']['record_id']) for p in pairs}=={('test','val'),('test','same')}
    assert all(p['similarity']>=.9 and p['match']=='jaccard_5grams' for p in pairs)


def test_projection_excludes_boilerplate_but_preserves_original_code():
    from training.audit_pretraining_overlap import record_views
    row={'record_id':'id','split':'train','messages':[{'role':'system','content':'system'},
         {'role':'user','content':'Review this code change.\n\nOriginal code:\nreturn x\n\nDiff:\n+ return y'},
         {'role':'assistant','content':'unrelated answer'}]}
    forms=record_views('code-review-comment-generation',row)
    assert any(v['kind']=='code' and v['text']=='return x' for v in forms)
    assert all('Review this code change.' not in v['text'] and 'unrelated answer' not in v['text'] for v in forms)


def make_bundle(tmp_path):
    source=tmp_path/'bundle'; source.mkdir()
    code='def add(a,b):\n    return a + b'
    row={'record_id':'a','split':'train','messages':[{'role':'system','content':'system'},
         {'role':'user','content':'Write documentation.\n\nFunction code:\n'+code},
         {'role':'assistant','content':'Add two values.'}]}
    archive=source/'documentation-training-ready.zip'
    with zipfile.ZipFile(archive,'w') as z:
        for split in ['train','validation','test']:
            z.writestr(split+'.jsonl',json.dumps(row)+'\n' if split=='train' else '')
    manifest={'datasets':{'documentation':{'records':1,'splits':{'train':1,'validation':0,'test':0}}},'build_stats':{'documentation':{'sha256':hashlib.sha256(archive.read_bytes()).hexdigest()}}}
    (source/'manifest.json').write_text(json.dumps(manifest))
    benchmark=tmp_path/'benchmarks.json'
    (tmp_path/'example.py').write_text(code)
    benchmark.write_text(json.dumps([{'id':'case','file':'example.py'}]))
    return source,benchmark


def test_bundle_audit_binds_real_benchmark_source_and_refuses_overwrite(tmp_path):
    from training.audit_pretraining_overlap import audit_bundle
    source,benchmark=make_bundle(tmp_path)
    out=tmp_path/'audit'
    report=audit_bundle(source,out,benchmark,project_root=tmp_path)
    assert report['verified_cross_split_pairs']==1
    assert report['benchmark_files'][0]['sha256']==hashlib.sha256((tmp_path/'example.py').read_bytes()).hexdigest()
    assert report['training_approved'] is False
    assert report['records_scanned']==1
    assert json.loads((out/'pairs.jsonl').read_text())['left']['split']=='benchmark'
    assert {p.name for p in out.iterdir()}=={'pairs.jsonl','report.json'}
    with pytest.raises(FileExistsError):audit_bundle(source,out,benchmark,project_root=tmp_path)


def test_bad_source_hash_and_missing_benchmark_fail_before_publication(tmp_path):
    from training.audit_pretraining_overlap import audit_bundle
    source,benchmark=make_bundle(tmp_path)
    with (source/'documentation-training-ready.zip').open('ab') as stream:stream.write(b'changed')
    with pytest.raises(ValueError,match='SHA256'):audit_bundle(source,tmp_path/'bad',benchmark,project_root=tmp_path)
    assert not (tmp_path/'bad').exists()


@pytest.mark.parametrize('left,right', [('return `a b`','return `a  b`'),('return /a b/','return /a  b/')])
def test_javascript_literal_whitespace_is_not_an_exact_match(tmp_path,left,right):
    from training.audit_pretraining_overlap import detect_overlaps
    assert list(detect_overlaps([view('t','test',left),view('r','train',right)],tmp_path/'index.sqlite'))==[]


@pytest.mark.parametrize('bad', ['empty','count','split','benchmark','duplicate_member'])
def test_incomplete_inventory_is_rejected(tmp_path,bad):
    from training.audit_pretraining_overlap import audit_bundle
    source,benchmark=make_bundle(tmp_path)
    data=json.loads((source/'manifest.json').read_text())
    if bad=='empty':data['datasets']={}
    if bad=='count':data['datasets']['documentation']['records']=2
    if bad=='split':data['datasets']['documentation']['splits']['train']=2
    if bad=='benchmark':benchmark.write_text('[{"id":"bad","file":""}]')
    if bad=='duplicate_member':
        path=source/'documentation-training-ready.zip'
        with pytest.warns(UserWarning),zipfile.ZipFile(path,'a') as z:z.writestr('train.jsonl','')
        data['build_stats']['documentation']['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    (source/'manifest.json').write_text(json.dumps(data))
    with pytest.raises(ValueError):audit_bundle(source,tmp_path/'bad',benchmark,project_root=tmp_path)
    assert not (tmp_path/'bad').exists()


def test_benchmark_read_hash_race_cannot_bind_unscanned_bytes(tmp_path,monkeypatch):
    import training.audit_pretraining_overlap as module
    source,benchmark=make_bundle(tmp_path)
    original=module.sha256_file
    def changed(path):
        if path==tmp_path/'example.py':path.write_text('completely different source')
        return original(path)
    monkeypatch.setattr(module,'sha256_file',changed)
    with pytest.raises(ValueError,match='Benchmark source changed'):
        module.audit_bundle(source,tmp_path/'bad',benchmark,project_root=tmp_path)
    assert not (tmp_path/'bad').exists()


def test_same_split_duplicates_do_not_load_candidate_payloads(tmp_path,monkeypatch):
    import training.audit_pretraining_overlap as module
    original=module.sqlite3.connect
    statements=[]
    def traced(*args,**kwargs):
        db=original(*args,**kwargs);db.set_trace_callback(statements.append);return db
    monkeypatch.setattr(module.sqlite3,'connect',traced)
    rows=[view(str(i),'test','return x') for i in range(200)]
    assert list(module.detect_overlaps(rows,tmp_path/'index.sqlite'))==[]
    assert not [s for s in statements if s.startswith('SELECT ref,tokens,features')]


def test_missing_benchmark_file_is_not_silently_skipped(tmp_path):
    from training.audit_pretraining_overlap import audit_bundle
    source,benchmark=make_bundle(tmp_path)
    (tmp_path/'example.py').unlink()
    with pytest.raises(FileNotFoundError):audit_bundle(source,tmp_path/'bad',benchmark,project_root=tmp_path)
    assert not (tmp_path/'bad').exists()
