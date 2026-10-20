from pathlib import Path

import pytest


class CharacterTokenizer:
    all_special_tokens=['<boundary>']
    def apply_chat_template(self,messages,*,tokenize,add_generation_prompt):
        text=''.join('['+m['role']+']'+m['content']+'[end]' for m in messages)
        if add_generation_prompt:text+='[assistant]'
        return [ord(c) for c in text] if tokenize else text
    def __call__(self,text,**kwargs):
        return {'input_ids':[ord(c) for c in text],'attention_mask':[1]*len(text),
                'offset_mapping':[(i,i+1) for i in range(len(text))]}


def row(split='train'):
    return {'record_id':'id','split':split,'training_ready':True,
            'messages':[{'role':'system','content':'rules'},{'role':'user','content':'question'},
                        {'role':'assistant','content':'answer'}]}


def test_prompt_and_header_are_masked_but_answer_and_end_are_supervised():
    from training.training_format import format_example
    result=format_example(row(),CharacterTokenizer())
    assert ''.join(chr(i) for i in result['input_ids'])=='[system]rules[end][user]question[end][assistant]answer[end]'
    assert ''.join(chr(i) for i in result['labels'] if i!=-100)=='answer[end]'
    assert result['labels'][:48]==[-100]*48
    assert result['labels'][48] == ord('a')
    assert len(result['input_ids'])==len(result['labels'])==len(result['attention_mask'])


@pytest.mark.parametrize('bad',['test','unapproved','tool','literal_boundary','too_long','wrong_cached_tokens'])
def test_unsafe_or_mismatched_training_input_is_not_silently_accepted(bad):
    from training.training_format import format_example
    value=row()
    if bad=='test':value['split']='test'
    if bad=='unapproved':value['semantic_review']='pending'
    if bad=='tool':value['messages'][2]['tool_calls']=[]
    if bad=='literal_boundary':value['messages'][1]['content']='<boundary>'
    if bad=='too_long':value['messages'][2]['content']='x'*3000
    if bad=='wrong_cached_tokens':value['token_count']=1
    with pytest.raises(ValueError):format_example(value,CharacterTokenizer())


def test_padding_never_contributes_to_loss():
    from training.training_format import collate_examples
    a={'input_ids':[1,2,3],'labels':[-100,-100,3],'attention_mask':[1,1,1]}
    b={'input_ids':[4,5],'labels':[-100,5],'attention_mask':[1,1]}
    batch=collate_examples([a,b],pad_token_id=99)
    assert batch['input_ids'].tolist()==[[1,2,3],[4,5,99]]
    assert batch['labels'].tolist()==[[-100,-100,3],[-100,5,-100]]
    assert batch['attention_mask'].tolist()==[[1,1,1],[1,1,0]]


@pytest.mark.parametrize('answer',['OK','  indented answer','\nإجابة بالعربية'])
def test_real_local_qwen_template_masks_response_without_losing_unicode(answer):
    from training.training_format import format_example,load_pinned_tokenizer
    import hashlib
    folder=Path(__file__).resolve().parents[2]/'training/tokenizers/Qwen2.5-Coder-7B-Instruct'
    hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir() if p.is_file()}
    tokenizer=load_pinned_tokenizer(folder,hashes)
    value=row('validation');value['messages'][2]['content']=answer
    result=format_example(value,tokenizer)
    supervised=tokenizer.decode([i for i in result['labels'] if i!=-100])
    assert supervised.endswith(answer+'<|im_end|>\n')
    assert 'rules' not in supervised and 'question' not in supervised and 'assistant' not in supervised


def test_tokenizer_hash_mismatch_fails_before_load(tmp_path):
    from training.training_format import load_pinned_tokenizer
    (tmp_path/'tokenizer_config.json').write_text('{}')
    with pytest.raises(ValueError,match='hash'):
        load_pinned_tokenizer(tmp_path,{'tokenizer_config.json':'0'*64})
