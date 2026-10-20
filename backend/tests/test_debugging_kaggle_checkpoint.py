import json
from pathlib import Path

import pytest


def checkpoint(tmp_path,step=10):
    path=tmp_path/f'checkpoint-{step}';path.mkdir()
    for name in ('adapter_config.json','adapter_model.safetensors','optimizer.pt','scheduler.pt',
                 'rng_state_0.pth','rng_state_1.pth','scaler.pt'):
        (path/name).write_bytes(b'fixture')
    (path/'trainer_state.json').write_text(json.dumps({'global_step':step}))
    return path


def test_complete_checkpoint_can_be_verified_and_restored(tmp_path):
    from training.kaggle.debugging_checkpoint import seal_checkpoint,verify_checkpoint,restore_checkpoint
    path=checkpoint(tmp_path);seal_checkpoint(path,'a'*64)
    assert verify_checkpoint(path,'a'*64)['step']==10
    restored=restore_checkpoint(path,tmp_path/'new-output','a'*64)
    assert restored.name=='checkpoint-10'
    assert (restored/'optimizer.pt').read_bytes()==b'fixture'


@pytest.mark.parametrize('missing',['optimizer.pt','rng_state_1.pth','scaler.pt','adapter_model.safetensors'])
def test_partial_state_never_gets_a_complete_marker(tmp_path,missing):
    from training.kaggle.debugging_checkpoint import seal_checkpoint
    path=checkpoint(tmp_path);(path/missing).unlink()
    with pytest.raises(ValueError):seal_checkpoint(path,'a'*64)
    assert not (path/'complete.json').exists()


@pytest.mark.parametrize('bad',['file','binding','path'])
def test_tampering_and_different_configuration_are_rejected(tmp_path,bad):
    from training.kaggle.debugging_checkpoint import seal_checkpoint,verify_checkpoint
    path=checkpoint(tmp_path);seal_checkpoint(path,'a'*64)
    if bad=='file':(path/'optimizer.pt').write_bytes(b'changed')
    if bad=='path':
        marker=json.loads((path/'complete.json').read_text());marker['files']['../outside']='0'*64
        (path/'complete.json').write_text(json.dumps(marker))
    with pytest.raises(ValueError):verify_checkpoint(path,'b'*64 if bad=='binding' else 'a'*64)


def test_resume_ignores_incomplete_checkpoint_and_uses_highest_valid_step(tmp_path):
    from training.kaggle.debugging_checkpoint import seal_checkpoint,find_resume
    first=checkpoint(tmp_path,10);seal_checkpoint(first,'a'*64)
    checkpoint(tmp_path,20)
    assert find_resume([tmp_path],'a'*64)==first


def test_same_step_conflicting_checkpoints_are_not_silently_chosen(tmp_path):
    from training.kaggle.debugging_checkpoint import seal_checkpoint,find_resume
    left=tmp_path/'left';right=tmp_path/'right';left.mkdir();right.mkdir()
    a=checkpoint(left);b=checkpoint(right);(b/'optimizer.pt').write_bytes(b'different')
    seal_checkpoint(a,'a'*64);seal_checkpoint(b,'a'*64)
    with pytest.raises(ValueError,match='Ambiguous'):find_resume([tmp_path],'a'*64)
