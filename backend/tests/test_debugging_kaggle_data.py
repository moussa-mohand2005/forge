import hashlib
import json
import zipfile
from pathlib import Path

import pytest
from test_training_format import CharacterTokenizer


def fixture(tmp_path):
    rows={s:[{'record_id':s,'split':s,'training_ready':True,
              'messages':[{'role':'system','content':'rules'},{'role':'user','content':'question'},
                          {'role':'assistant','content':'answer'}]}] for s in ('train','validation')}
    raw={s:(json.dumps(items[0])+'\n').encode() for s,items in rows.items()}
    folder=tmp_path/'data';folder.mkdir()
    for s,value in raw.items():(folder/(s+'.jsonl')).write_bytes(value)
    (folder/'test.jsonl').write_bytes(b'NOT JSON: must never be parsed')
    archive=tmp_path/'debugging-training-ready.zip'
    with zipfile.ZipFile(archive,'w') as z:
        for p in folder.iterdir():z.write(p,p.name)
    return folder,archive,{s:hashlib.sha256(v).hexdigest() for s,v in raw.items()}


@pytest.mark.parametrize('zipped',[False,True])
def test_exact_train_validation_read_without_parsing_test(tmp_path,zipped):
    from training.kaggle.debugging_data import load_rows,encode_rows
    folder,archive,hashes=fixture(tmp_path)
    rows=load_rows(archive if zipped else folder,hashes=hashes,counts={'train':1,'validation':1})
    assert list(rows)==['train','validation']
    result=encode_rows(rows,CharacterTokenizer())
    assert ''.join(chr(x) for x in result['train'][0]['labels'] if x!=-100)=='answer[end]'
    assert len(result['validation'])==1


def test_modified_data_fails_closed(tmp_path):
    from training.kaggle.debugging_data import load_rows
    folder,_,hashes=fixture(tmp_path)
    (folder/'train.jsonl').write_bytes(b'changed')
    with pytest.raises(ValueError,match='hash'):load_rows(folder,hashes=hashes,counts={'train':1,'validation':1})


def test_ambiguous_matching_inputs_are_not_selected_arbitrarily(tmp_path):
    from training.kaggle.debugging_data import discover_source
    folder,archive,hashes=fixture(tmp_path)
    # Two representations of the same source are harmless; prefer the verified ZIP.
    assert discover_source(tmp_path,hashes=hashes,archive_hash=hashlib.sha256(archive.read_bytes()).hexdigest())==archive


def test_real_debugging_counts_and_pins():
    from training.kaggle.debugging_data import load_rows
    root=Path(__file__).resolve().parents[2]
    rows=load_rows(root/'datasets/training-overlap-screened-20261013/debugging-training-ready.zip')
    assert {k:len(v) for k,v in rows.items()}=={'train':756,'validation':31}
