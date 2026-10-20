import hashlib
import json
import zipfile

import pytest


def setup(tmp_path):
    bundle=tmp_path/'bundle'; bundle.mkdir()
    archive=bundle/'demo-training-ready.zip'
    rows=[{'record_id':'a','split':'train','token_count':100,'training_ready':True,'metadata':{'language':'Python','source':'A'}},
          {'record_id':'b','split':'train','token_count':200,'training_ready':False,'metadata':{'lang':'py'}},
          {'record_id':'c','split':'test','token_count':300,'training_ready':True,'metadata':{}}]
    with zipfile.ZipFile(archive,'w') as z:
        for split in ('train','validation','test'):
            z.writestr(split+'.jsonl',''.join(json.dumps(r)+'\n' for r in rows if r['split']==split))
    manifest={'datasets':{'demo':{'records':3,'splits':{'train':2,'validation':0,'test':1}}},
              'build_stats':{'demo':{'sha256':hashlib.sha256(archive.read_bytes()).hexdigest()}}}
    (bundle/'manifest.json').write_text(json.dumps(manifest))
    tokenizer=tmp_path/'tokenizer';tokenizer.mkdir()
    (tokenizer/'tokenizer_config.json').write_text(json.dumps({'chat_template':'{{ messages }}'}))
    (tokenizer/'tokenizer.json').write_text('{}')
    return bundle/'manifest.json',tokenizer,tmp_path/'profile'


def test_profiles_all_splits_and_preserves_unknown_and_unapproved_counts(tmp_path):
    from training.profile_training_bundle import profile_bundle
    manifest,tokenizer,out=setup(tmp_path)
    report=profile_bundle(manifest,tokenizer,out)
    train=report['datasets']['demo']['splits']['train']
    assert train['records']==2 and train['eligible_flag_true']==1 and train['not_approved']==1
    assert train['languages']=={'python':2}
    assert train['sources']=={'A':1,'unknown':1}
    assert train['tokens']=={'total':300,'minimum':100,'maximum':200,'mean':150.0}
    assert report['datasets']['demo']['splits']['test']['languages']=={'unknown':1}
    assert report['sampling_proposal']['split']=='train'
    assert report['sampling_proposal']['status']=='not_finalized_pending_quality_and_overlap'
    assert report['training_approved'] is False
    assert report['tokenizer']['add_generation_prompt'] is False
    assert report['tokenizer']['files']['tokenizer_config.json']==hashlib.sha256((tokenizer/'tokenizer_config.json').read_bytes()).hexdigest()
    assert (out/'dataset-cards.md').is_file()


def test_profile_uses_eligible_training_counts_not_test_or_unapproved_for_proposed_weights(tmp_path):
    from training.profile_training_bundle import profile_bundle
    manifest,tokenizer,out=setup(tmp_path)
    report=profile_bundle(manifest,tokenizer,out)
    assert report['sampling_proposal']['eligible_train_records']=={'demo':1}
    assert report['sampling_proposal']['task_probabilities']=={'demo':1.0}


@pytest.mark.parametrize('bad', ['hash','count','split','missing_template'])
def test_incomplete_profile_never_publishes_success(tmp_path,bad):
    from training.profile_training_bundle import profile_bundle
    manifest,tokenizer,out=setup(tmp_path)
    data=json.loads(manifest.read_text())
    if bad=='hash':data['build_stats']['demo']['sha256']='0'*64
    if bad=='count':data['datasets']['demo']['records']=4
    if bad=='split':data['datasets']['demo']['splits']['train']=3
    if bad=='missing_template':(tokenizer/'tokenizer_config.json').write_text('{}')
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError):profile_bundle(manifest,tokenizer,out)
    assert not out.exists()


def test_profile_refuses_existing_artifacts(tmp_path):
    from training.profile_training_bundle import profile_bundle
    manifest,tokenizer,out=setup(tmp_path);out.mkdir()
    with pytest.raises(FileExistsError):profile_bundle(manifest,tokenizer,out)


@pytest.mark.parametrize('status',['unknown','Pending','rejected',None,''])
def test_explicit_unapproved_review_status_never_enters_sampling(tmp_path,status):
    from training.profile_training_bundle import profile_bundle
    manifest,tokenizer,out=setup(tmp_path)
    archive=manifest.parent/'demo-training-ready.zip'
    with zipfile.ZipFile(archive) as z: contents={n:z.read(n) for n in z.namelist()}
    rows=[json.loads(raw) for raw in contents['train.jsonl'].splitlines()]
    rows[0]['semantic_review']=status
    contents['train.jsonl']=''.join(json.dumps(r)+'\n' for r in rows).encode()
    with zipfile.ZipFile(archive,'w') as z:
        for name,content in contents.items():z.writestr(name,content)
    data=json.loads(manifest.read_text());data['build_stats']['demo']['sha256']=hashlib.sha256(archive.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(data))
    report=profile_bundle(manifest,tokenizer,out)
    assert report['sampling_proposal']['eligible_train_records']=={'demo':0}


def test_config_template_and_file_hash_bind_same_read_bytes(tmp_path,monkeypatch):
    import training.profile_training_bundle as module
    manifest,tokenizer,out=setup(tmp_path)
    original=module.sha256_file
    def changed(path):
        if path==tokenizer/'tokenizer_config.json':path.write_text('{"chat_template":"changed"}')
        return original(path)
    monkeypatch.setattr(module,'sha256_file',changed)
    with pytest.raises(ValueError,match='Tokenizer changed'):module.profile_bundle(manifest,tokenizer,out)
    assert not out.exists()


def test_binary_tokenizer_asset_is_hashed_and_change_rejected(tmp_path,monkeypatch):
    import training.profile_training_bundle as module
    manifest,tokenizer,out=setup(tmp_path)
    binary=tokenizer/'tokenizer.model';binary.write_bytes(b'original model')
    original=module.iter_archive
    def changed(path):
        for row in original(path):
            binary.write_bytes(b'changed model')
            yield row
    monkeypatch.setattr(module,'iter_archive',changed)
    with pytest.raises(ValueError,match='Tokenizer changed'):module.profile_bundle(manifest,tokenizer,out)
    assert not out.exists()
