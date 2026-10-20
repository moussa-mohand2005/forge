import copy
import json
import zipfile

import pytest


def row(rid, split, repo='org/project', code='old code', task='comment_generation'):
    prompt = 'Review this code change.\n\nOriginal code:\n' + code + '\n\nDiff:\n- old\n+ new'
    if task == 'code_refinement':
        prompt = ('Improve the code according to this review comment. Return revised code only.\n\n'
                  'Original code:\n' + code + '\n\nReview comment:\nuse new\n\nChange context:\n- old\n+ new')
    if task == 'diff_quality':
        prompt = prompt.replace('Review this code change.', 'Classify this code change. Return only 0 for low quality or 1 for high quality.')
    return {'record_id': rid, 'split': split, 'task': task, 'metadata': {'repo': repo},
            'token_count': 100, 'prepared_for_training': True,
            'messages': [{'role': 'system', 'content': 'system'}, {'role': 'user', 'content': prompt},
                         {'role': 'assistant', 'content': '1' if task == 'diff_quality' else '+ new'}]}


def bundle(tmp_path, datasets):
    source = tmp_path / 'source'
    source.mkdir()
    spec = {'training_policy': {'license_review_required': False}, 'datasets': {}, 'build_stats': {}}
    from hashlib import sha256
    for name, rows in datasets.items():
        filename = name + '-training-ready.zip'
        with zipfile.ZipFile(source / filename, 'w') as archive:
            for split in ('train', 'validation', 'test'):
                archive.writestr(split+'.jsonl', ''.join(json.dumps(r)+'\n' for r in rows if r['split'] == split))
        spec['datasets'][name] = {'sources': [filename]}
        spec['build_stats'][name] = {'archive': filename, 'sha256': sha256((source / filename).read_bytes()).hexdigest()}
    (source/'manifest.json').write_text(json.dumps(spec), encoding='utf-8')
    return source, tmp_path/'output'


def read_rows(output, name):
    with zipfile.ZipFile(output/(name+'-training-ready.zip')) as archive:
        return [json.loads(line) for split in ('train','validation','test')
                for line in archive.read(split+'.jsonl').splitlines()]


def test_transitive_group_excludes_lower_priority_without_moving_rows(tmp_path):
    # Repo joins a/b, shared original code joins b/c, therefore a must not survive.
    a = row('a', 'train', 'ORG/Repo.git', 'code a')
    b = row('b', 'validation', 'https://github.com/org/repo/', 'shared code')
    c = row('c', 'test', 'different/repo', 'shared code', 'diff_quality')
    d = row('d', 'train', 'unrelated/repo', 'unique code')
    source, output = bundle(tmp_path, {'code-review-comment-generation': [a,b,d], 'code-review-diff-quality': [c]})
    from training.repair_dataset_blockers import repair_bundle
    repair_bundle(source, output, token_counter=lambda messages: 110)
    assert [(r['record_id'],r['split']) for r in read_rows(output,'code-review-comment-generation')] == [('d','train')]
    assert [(r['record_id'],r['split']) for r in read_rows(output,'code-review-diff-quality')] == [('c','test')]
    excluded = [json.loads(x) for x in (output/'exclusions.jsonl').read_text().splitlines()]
    assert {x['record_id'] for x in excluded} == {'a','b'}


def test_project_slug_alias_and_code_analysis_repository_normalization(tmp_path):
    source, output = bundle(tmp_path, {
        'code-review-comment-generation': [row('a','train','microsoft/codebert','first'), row('keep','train','keep/repo','unique')],
        'code-review-diff-quality': [row('b','test','microsoft-codebert','second', 'diff_quality')],
        'code-analysis': [row('c','train','https://github.com/Org/Repo.git','x'), row('d','test','org/repo','y')],
    })
    from training.repair_dataset_blockers import repair_bundle, audit_group_separation
    repair_bundle(source, output, token_counter=lambda messages: 110)
    assert [r['record_id'] for r in read_rows(output,'code-review-comment-generation')] == ['keep']
    assert [r['record_id'] for r in read_rows(output,'code-analysis')] == ['d']
    assert audit_group_separation(output)['cross_split_keys'] == 0


def test_refinement_removes_answer_context_and_recounts_without_changing_target(tmp_path):
    original = row('ref','train', task='code_refinement')
    source, output = bundle(tmp_path, {'code-review-code-refinement': [original]})
    from training.repair_dataset_blockers import repair_bundle
    repair_bundle(source, output, token_counter=lambda messages: 137)
    fixed = read_rows(output,'code-review-code-refinement')[0]
    assert 'diff excerpt' in fixed['messages'][1]['content']
    assert 'Change context:' not in fixed['messages'][1]['content']
    assert '+ new' not in fixed['messages'][1]['content']
    assert fixed['messages'][2] == original['messages'][2]
    assert fixed['token_count'] == 137
    assert original['messages'][1]['content'].startswith('Improve the code')


@pytest.mark.parametrize('target', ['0','1'])
def test_quality_keeps_numeric_source_label_without_quality_claim(tmp_path, target):
    original = row('q','train',task='diff_quality')
    original['messages'][2]['content'] = target
    source, output = bundle(tmp_path, {'code-review-diff-quality': [original]})
    from training.repair_dataset_blockers import repair_bundle
    repair_bundle(source, output, token_counter=lambda messages: 120)
    fixed = read_rows(output,'code-review-diff-quality')[0]
    assert fixed['messages'][2]['content'] == target
    assert 'source dataset review label' in fixed['messages'][1]['content']
    assert 'high quality' not in fixed['messages'][1]['content']


def test_changed_conversation_is_dropped_when_recount_exceeds_budget(tmp_path):
    source, output = bundle(tmp_path, {'code-review-code-refinement': [row('drop','train',task='code_refinement'), row('keep','test','other/repo','other', 'code_refinement')]})
    from training.repair_dataset_blockers import repair_bundle
    repair_bundle(source, output, token_counter=lambda messages: 2049 if 'old code' in messages[1]['content'] else 2048)
    assert [r['record_id'] for r in read_rows(output,'code-review-code-refinement')] == ['keep']


def test_refuses_existing_output_and_tampered_source(tmp_path):
    source, output = bundle(tmp_path, {'code-review-comment-generation': [row('a','train')]})
    from training.repair_dataset_blockers import repair_bundle
    output.mkdir()
    with pytest.raises(FileExistsError):
        repair_bundle(source, output, token_counter=lambda messages: 10)
    output.rmdir()
    with (source/'code-review-comment-generation-training-ready.zip').open('ab') as stream:
        stream.write(b'tampered')
    with pytest.raises(ValueError, match='SHA256'):
        repair_bundle(source, output, token_counter=lambda messages: 10)


def test_missing_review_provenance_fails_closed(tmp_path):
    missing = row('a','train')
    missing['metadata'] = {}
    source, output = bundle(tmp_path, {'code-review-comment-generation': [missing, row('keep','test','valid/repo','valid')]})
    from training.repair_dataset_blockers import repair_bundle
    repair_bundle(source, output, token_counter=lambda messages: 10)
    assert [r['record_id'] for r in read_rows(output,'code-review-comment-generation')] == ['keep']
    excluded = [json.loads(x) for x in (output/'exclusions.jsonl').read_text().splitlines()]
    assert excluded[0]['record_id'] == 'a'
    assert excluded[0]['reason'] == 'missing_repository_provenance'


def test_notebook_producer_emits_honest_contracts_without_solution_context(tmp_path, monkeypatch):
    import runpy
    from pathlib import Path
    builder = Path(__file__).resolve().parents[2]/'training/colab/build_code_review_notebook.py'
    monkeypatch.chdir(tmp_path)
    namespace = runpy.run_path(str(builder))
    globals_ = {'re': __import__('re'), 'hashlib': __import__('hashlib')}
    for cell in namespace['nb'].cells:
        if cell.cell_type == 'code' and (cell.source.startswith('SECRET =') or cell.source.startswith('def members')):
            exec(cell.source, globals_)
    refinement = globals_['normalize_refinement']({'oldf':'old code', 'hunk':'- old\n+ target', 'comment':'fix it', 'new':'+ target'})
    assert 'diff excerpt' in refinement['messages'][1]['content']
    assert '+ target' not in refinement['messages'][1]['content']
    quality = globals_['normalize_quality']({'oldf':'old', 'patch':'patch', 'y':1})
    assert quality['messages'][2]['content'] == '1'
    assert 'source dataset review label' in quality['messages'][1]['content']
    assert globals_['normalize_quality']({'oldf':'old', 'patch':'patch', 'y':True}) is None


def test_auditor_detects_cross_task_payload_leakage(tmp_path):
    source, output = bundle(tmp_path, {
        'code-review-comment-generation': [row('a','train','org/a','same')],
        'code-review-diff-quality': [row('b','test','org/b','same','diff_quality')],
    })
    from training.repair_dataset_blockers import audit_group_separation
    assert audit_group_separation(source)['cross_split_keys'] > 0


def test_rewrite_does_not_mutate_input_and_rejects_unknown_contract():
    from training.repair_dataset_blockers import rewrite_contract
    original = row('a','train',task='code_refinement')
    snapshot = copy.deepcopy(original)
    rewrite_contract('code-review-code-refinement', original)
    assert original == snapshot
    original['messages'][1]['content'] = 'unknown prompt'
    with pytest.raises(ValueError, match='contract'):
        rewrite_contract('code-review-code-refinement', original)


@pytest.mark.parametrize('name,task', [('code-review-code-refinement','code_refinement'),('code-review-diff-quality','diff_quality')])
def test_rewrite_already_corrected_producer_contract_is_safe(name, task):
    from training.repair_dataset_blockers import rewrite_contract
    fixed = rewrite_contract(name, row('a','train',task=task))
    again = rewrite_contract(name, fixed)
    assert again == fixed


def build_notebook(tmp_path, monkeypatch):
    import runpy
    from pathlib import Path
    builder = Path(__file__).resolve().parents[2]/'training/colab/build_code_review_notebook.py'
    monkeypatch.chdir(tmp_path)
    return runpy.run_path(str(builder))['nb']


def test_notebook_writes_all_records_and_refuses_rerun_without_mutation(tmp_path, monkeypatch):
    from collections import Counter
    import hashlib
    import re
    nb = build_notebook(tmp_path, monkeypatch)
    archives, output = tmp_path/'archives', tmp_path/'cleaned'
    archives.mkdir()
    fixtures = {
        'Comment_Generation.zip': lambda i: {'oldf':str(i)+'A'*10000,'patch':'- old\n+ new','msg':'please simplify this loop'},
        'Code_Refinement.zip': lambda i: {'oldf':str(i)+'A'*10000,'hunk':'- old\n+ new','comment':'simplify','new':'+ new'},
        'Diff_Quality_Estimation.zip': lambda i: {'oldf':str(i)+'A'*10000,'patch':'- old\n+ new','y':1},
    }
    for filename, fixture in fixtures.items():
        with zipfile.ZipFile(archives/filename,'w') as z:
            z.writestr('train.jsonl', ''.join(json.dumps(fixture(i))+'\n' for i in range(3)))
            z.writestr('test.jsonl',json.dumps(fixture(9))+'\n')
    namespace = {'ARCHIVES':archives,'OUTPUT':output,'Counter':Counter,'hashlib':hashlib,'re':re,'json':json,'zipfile':zipfile}
    for cell in nb.cells:
        if cell.cell_type == 'code' and cell.source.startswith(('SECRET =','def members','CONFIG =')):
            exec(cell.source,namespace)
    for task in ('comment_generation','code_refinement','diff_quality'):
        actual = [json.loads(raw) for raw in (output/task/'train.jsonl').read_text().splitlines()]
        assert len(actual) == 3
        assert len({r['record_id'] for r in actual}) == 3
        assert len((output/task/'test.jsonl').read_text().splitlines()) == 1
    snapshot = {p.relative_to(output):p.read_bytes() for p in output.rglob('*') if p.is_file()}
    with pytest.raises(FileExistsError):
        namespace['clean_archive']('Comment_Generation.zip','comment_generation',namespace['normalize_comment'])
    assert {p.relative_to(output):p.read_bytes() for p in output.rglob('*') if p.is_file()} == snapshot


def test_notebook_archive_cache_compares_content_not_only_size(tmp_path, monkeypatch):
    import ast
    import hashlib
    import shutil
    nb = build_notebook(tmp_path, monkeypatch)
    setup = next(c.source for c in nb.cells if c.cell_type == 'code' and 'DRIVE_SOURCE' in c.source)
    functions = [n for n in ast.parse(setup).body if isinstance(n, ast.FunctionDef)]
    namespace = {'hashlib':hashlib,'shutil':shutil}
    exec(compile(ast.Module(body=functions,type_ignores=[]),'<cache-functions>','exec'),namespace)
    assert 'copy_verified_archive' in namespace, 'Missing content-verified cache function'
    source, target = tmp_path/'source.zip', tmp_path/'cached.zip'
    source.write_bytes(b'new bytes')
    target.write_bytes(b'old bytes')
    namespace['copy_verified_archive'](source,target)
    assert target.read_bytes() == b'new bytes'


def test_notebook_refuses_existing_task_directory_before_any_write(tmp_path, monkeypatch):
    import ast
    from collections import Counter
    nb = build_notebook(tmp_path,monkeypatch)
    output = tmp_path/'cleaned'
    (output/'comment_generation').mkdir(parents=True)
    sentinel = output/'comment_generation'/'summary.json'
    sentinel.write_bytes(b'keep original')
    cell = next(c.source for c in nb.cells if c.cell_type == 'code' and c.source.startswith('CONFIG ='))
    archives = tmp_path/'archives'
    archives.mkdir()
    with zipfile.ZipFile(archives/'archive.zip','w') as z:
        z.writestr('train.jsonl','')
    namespace = {'OUTPUT':output,'ARCHIVES':archives,'Counter':Counter,'zipfile':zipfile,'json':json}
    members_cell = next(c.source for c in nb.cells if c.cell_type == 'code' and c.source.startswith('def members'))
    exec(members_cell,namespace)
    functions = [n for n in ast.parse(cell).body if isinstance(n, ast.FunctionDef)]
    exec(compile(ast.Module(body=functions,type_ignores=[]),'<clean-function>','exec'),namespace)
    with pytest.raises(FileExistsError):
        namespace['clean_archive']('archive.zip','comment_generation',None)
    assert sentinel.read_bytes() == b'keep original'
