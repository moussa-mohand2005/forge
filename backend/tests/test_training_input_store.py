import hashlib
import json
import zipfile

import pytest

from test_training_format import CharacterTokenizer


def fixture(tmp_path):
    root=tmp_path/'bundle';root.mkdir()
    rows={s:[{'record_id':s,'split':s,'training_ready':True,'metadata':{'language':'python'},
              'messages':[{'role':'system','content':'rules'},{'role':'user','content':'question'},
                          {'role':'assistant','content':'answer'}]}] for s in ('train','validation','test')}
    archive=root/'small-training-ready.zip'
    with zipfile.ZipFile(archive,'w') as z:
        for split,items in rows.items():z.writestr(split+'.jsonl',''.join(json.dumps(r)+'\n' for r in items))
    manifest={'datasets':{'small':{'splits':{'train':1,'validation':1,'test':1}}},
              'build_stats':{'small':{'sha256':hashlib.sha256(archive.read_bytes()).hexdigest()}}}
    path=root/'manifest.json';path.write_text(json.dumps(manifest))
    from training.training_sampling import build_sampling_plan
    profile={'source_manifest_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
             'datasets':{'small':{'splits':{'train':{'records':1,'eligible_flag_true':1,'not_approved':0,'languages':{'py':1}}}}}}
    return path,build_sampling_plan(profile),rows


def test_store_uses_train_weights_unweighted_validation_and_no_test(tmp_path):
    from training.training_input_store import build_input_store,StoredDataset,make_loader
    manifest,plan,rows=fixture(tmp_path)
    out=tmp_path/'store';report=build_input_store(manifest,plan,out)
    assert report['counts']=={'train':1,'validation':1}
    assert report['training_approved'] is False
    train=StoredDataset(out,'train',CharacterTokenizer())
    val=StoredDataset(out,'validation',CharacterTokenizer())
    assert len(train)==len(val)==1
    assert ''.join(chr(i) for i in train[0]['labels'] if i!=-100)=='answer[end]'
    loader=make_loader(train,batch_size=1,pad_token_id=99,seed=42,draws=8)
    assert len(list(loader))==8
    assert type(make_loader(val,batch_size=1,pad_token_id=99).sampler).__name__=='SequentialSampler'
    with pytest.raises(ValueError):StoredDataset(out,'test',CharacterTokenizer())


@pytest.mark.parametrize('bad',['manifest','archive','pending_train','existing'])
def test_store_rejects_mismatch_and_never_overwrites(tmp_path,bad):
    from training.training_input_store import build_input_store
    path,plan,rows=fixture(tmp_path);out=tmp_path/'store'
    if bad=='manifest':plan['source_manifest_sha256']='0'*64
    if bad=='archive':(path.parent/'small-training-ready.zip').write_bytes(b'bad')
    if bad=='pending_train':
        rows['train'][0]['semantic_review']='pending'
        archive=path.parent/'small-training-ready.zip'
        with zipfile.ZipFile(archive,'w') as z:
            for split,items in rows.items():z.writestr(split+'.jsonl',''.join(json.dumps(r)+'\n' for r in items))
        data=json.loads(path.read_text());data['build_stats']['small']['sha256']=hashlib.sha256(archive.read_bytes()).hexdigest();path.write_text(json.dumps(data))
        plan['source_manifest_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    if bad=='existing':out.mkdir();(out/'keep').write_text('keep')
    with pytest.raises((ValueError,FileExistsError)):build_input_store(path,plan,out)
    if bad=='existing':assert (out/'keep').read_text()=='keep'
    else:assert not out.exists()


def test_weighted_epoch_order_is_reproducible_and_changes_by_epoch(tmp_path):
    from training.training_input_store import make_loader
    class Tiny:
        split='train'
        weights=[.1,.2,.7]
        def __len__(self):return 3
        def __getitem__(self,i):return {'input_ids':[i],'attention_mask':[1],'labels':[i]}
    def order(epoch):return [b['input_ids'].item() for b in make_loader(Tiny(),batch_size=1,pad_token_id=99,seed=42,epoch=epoch,draws=30)]
    assert order(0)==order(0)
    assert order(0)!=order(1)


def test_tampered_store_fails_closed_before_read(tmp_path):
    from training.training_input_store import build_input_store,StoredDataset
    path,plan,_=fixture(tmp_path);out=tmp_path/'store';build_input_store(path,plan,out)
    with (out/'records.sqlite').open('ab') as f:f.write(b'altered')
    with pytest.raises(ValueError,match='hash'):StoredDataset(out,'train',CharacterTokenizer())
