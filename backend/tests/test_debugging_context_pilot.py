import copy
import pytest


PATCH = 'diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1,2 +1,2 @@\n def f():\n-    return 1\n+    return 2\n'


def example(split='train'):
    return {'record_id': 'one', 'split': split, 'training_ready': True,
            'metadata': {'repository': 'owner/repo', 'base_commit': 'a'*40},
            'messages': [{'role': 'system', 'content': 'rules'},
                         {'role': 'user', 'content': 'Fix.\n\nProblem statement:\nwrong value\n\nTests:\n{}'},
                         {'role': 'assistant', 'content': PATCH}]}


class Tokenizer:
    all_special_tokens = ['<boundary>']
    def apply_chat_template(self, messages, *, tokenize, add_generation_prompt):
        text = ''.join('['+m['role']+']'+m['content']+'[end]' for m in messages)
        if add_generation_prompt: text += '[assistant]'
        return [ord(c) for c in text] if tokenize else text
    def __call__(self, text, **kwargs):
        return {'input_ids': list(map(ord,text)), 'offset_mapping': [(i,i+1) for i in range(len(text))]}


def test_deduplicate_preserves_code_indentation_and_only_whole_repeat():
    from training.prepare_debugging_context_pilot import deduplicate_issue
    issue = 'Bug\n```\ndef f():\n    return 1\n```'
    assert deduplicate_issue(issue+'\n\n'+issue) == (issue, True)
    assert deduplicate_issue(issue+'\nother') == (issue+'\nother', False)


def test_indentation_difference_is_not_a_duplicate_issue():
    from training.prepare_debugging_context_pilot import deduplicate_issue
    text='Bug\ndef f():\n    if x:\n        return 1\n\nBug\ndef f():\n    if x:\n    return 1'
    assert deduplicate_issue(text) == (text, False)


def test_modified_cache_is_not_accepted_as_original_source(tmp_path,monkeypatch):
    import io
    import training.prepare_debugging_context_pilot as pilot
    path=tmp_path/'owner/repo'/('a'*40)/'a.py';path.parent.mkdir(parents=True)
    path.write_bytes(b'altered')
    monkeypatch.setattr(pilot,'urlopen',lambda *args,**kwargs:io.BytesIO(b'original'))
    with pytest.raises(ValueError,match='cache'):
        pilot.fetch_cached(tmp_path,'owner/repo','a'*40,'a.py')
    assert path.read_bytes()==b'altered'


def test_cache_parent_link_cannot_redirect_writes(tmp_path):
    from training.prepare_debugging_context_pilot import fetch_cached
    cache=tmp_path/'cache';cache.mkdir();external=tmp_path/'external';external.mkdir()
    try:(cache/'owner').symlink_to(external,target_is_directory=True)
    except OSError:pytest.skip('symlink privilege unavailable')
    with pytest.raises(ValueError,match='cache'):
        fetch_cached(cache,'owner/repo','a'*40,'a.py')
    assert list(external.iterdir())==[]


def test_packaging_failure_never_leaves_success_report(tmp_path,monkeypatch):
    import json
    import training.prepare_debugging_context_pilot as pilot
    (tmp_path/'report.json').write_text('{"status":"building"}')
    def fail(*args,**kwargs):raise OSError('disk full')
    monkeypatch.setattr(pilot.zipfile,'ZipFile',fail)
    with pytest.raises(OSError,match='disk full'):
        pilot.publish_pilot(tmp_path,{'status':'pilot_prepared'})
    assert json.loads((tmp_path/'report.json').read_text())['status']=='building'


@pytest.mark.parametrize('path', ['../escape.py', '/absolute.py', 'C:/escape.py', '.git/config'])
def test_patch_rejects_unsafe_paths(path):
    from training.prepare_debugging_context_pilot import parse_patch
    with pytest.raises(ValueError): parse_patch(PATCH.replace('a.py',path))


def test_record_embeds_original_only_and_checks_real_git_without_execution():
    from training.prepare_debugging_context_pilot import prepare_record
    value = example(); before = copy.deepcopy(value)
    result = prepare_record(value, Tokenizer(), lambda repo,commit,path: b'def f():\n    return 1\n')
    assert value == before
    assert '    return 1' in result['messages'][1]['content']
    assert '    return 2' not in result['messages'][1]['content']
    assert result['messages'][2]['content'] == PATCH
    assert result['metadata']['source_context']['reference_patch_applies'] is True
    assert result['metadata']['source_context']['tests_executed'] is False
    assert result['metadata']['source_context']['selection'] == 'oracle_changed_file_old_hunks'


def test_context_mismatch_rejected_by_git():
    from training.prepare_debugging_context_pilot import prepare_record
    with pytest.raises(ValueError,match='patch'):
        prepare_record(example(),Tokenizer(),lambda *args:b'def f():\n    return 9\n')


def test_test_rows_and_over_budget_never_silently_used():
    from training.prepare_debugging_context_pilot import prepare_record
    with pytest.raises(ValueError,match='Train/Validation'):
        prepare_record(example('test'),Tokenizer(),lambda *args:b'')
    value=example();value['messages'][0]['content']='x'*2100
    with pytest.raises(ValueError,match='budget'):
        prepare_record(value,Tokenizer(),lambda *args:b'def f():\n    return 1\n')


def test_cleaner_keeps_diff_trailing_context_line():
    from training.clean_debugging_dataset import clean
    patch='diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1,2 +1,2 @@\n-old\n+new\n \n'
    assert clean(patch,50000,preserve_whitespace=True)==patch
    assert clean('  issue  ',100)=='issue'


def test_restore_only_verified_original_patch_without_mutating_old_row():
    from training.prepare_debugging_context_pilot import restore_source_patch
    row=example();row['metadata']['instance_id']='instance'
    raw=PATCH+' \n';row['messages'][2]['content']=raw.strip()
    source={'instance_id':'instance','repo':'owner/repo','base_commit':'a'*40,'patch':raw}
    result=restore_source_patch(row,source)
    assert result['messages'][2]['content']==raw
    assert row['messages'][2]['content']==raw.strip()
    assert result['metadata']['source_patch_whitespace_restored'] is True
    source['patch']='different answer'
    with pytest.raises(ValueError,match='source patch'):
        restore_source_patch(row,source)
