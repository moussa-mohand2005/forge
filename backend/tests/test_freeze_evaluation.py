"""Synthetic fixtures only: never freeze or modify the audited real bundle."""
import hashlib
import importlib
import json
import subprocess
import sys
import warnings
import zipfile
from pathlib import Path

import pytest


NAMES = (
    'code-analysis', 'code-review-code-refinement',
    'code-review-comment-generation', 'code-review-diff-quality',
    'debugging', 'devops', 'documentation', 'test-generation',
)
SPLITS = ('train', 'validation', 'test')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def row(name, number):
    return {
        'record_id': f'{name}:{number}', 'split': 'test', 'task': name,
        'messages': [
            {'role': 'system', 'content': 'Be precise.'},
            {'role': 'user', 'content': 'Input\n' + 'é' * 5000},
            {'role': 'assistant', 'content': f'SECRET TARGET {number}'},
        ],
        'target': {'answer': f'SECRET TARGET {number}'},
        'metadata': {'source': 'CVE' if name == 'code-analysis' else 'synthetic',
                     'repository': 'org/repo', 'source_row_id': number},
        'token_count': 6000, 'training_ready': False,
        'eligible_for_training': name != 'code-analysis',
        'semantic_review': 'pending', 'custom_flag': {'keep': [False, None]},
    }


def bundle(tmp_path, *, count=4, mutate=None, members=None):
    source = tmp_path / 'source'
    source.mkdir()
    spec = {'version': 1, 'status': 'candidate_pending_audit',
            'tokenizer': {'sha256': 'a' * 64, 'provenance': 'fixture only'},
            'datasets': {}, 'build_stats': {}}
    originals = {}
    for name in NAMES:
        rows = [row(name, i) for i in range(count)]
        if mutate:
            mutate(name, rows)
        originals[name] = rows
        filename = name + '.zip'
        entries = [(s + '.jsonl', 'invalid non-Test data; must never be read\n')
                   for s in ('train', 'validation')]
        entries.append(('test.jsonl', ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows)))
        if members:
            entries = members(name, entries)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            with zipfile.ZipFile(source / filename, 'w', zipfile.ZIP_DEFLATED) as archive:
                for member, value in entries:
                    archive.writestr(member, value)
        counts = {'train': 7, 'validation': 2, 'test': len(rows)}
        spec['datasets'][name] = {'name': name, 'sources': [filename],
                                  'records': sum(counts.values()), 'splits': counts,
                                  'token_count': {'tokenizer': 'fixture tokenizer provenance'}}
        spec['build_stats'][name] = {'archive': filename, 'sha256': sha(source / filename),
                                     'accepted': sum(counts.values()), 'splits': counts.copy()}
    manifest = source / 'manifest.json'
    manifest.write_text(json.dumps(spec), encoding='utf-8')
    return manifest, tmp_path / 'frozen', originals


def freezer():
    # An assertion gives an intentional RED instead of a collection/import error.
    import importlib.util
    assert importlib.util.find_spec('training.freeze_evaluation') is not None, 'freezer is not implemented'
    return importlib.import_module('training.freeze_evaluation')


def samples(output):
    return [json.loads(line) for line in (output / 'samples.jsonl').read_text(encoding='utf-8').splitlines()]


def edit_manifest(manifest, change):
    spec = json.loads(manifest.read_text())
    change(spec)
    manifest.write_text(json.dumps(spec), encoding='utf-8')


def test_min_k_per_dataset_full_rows_and_target_free_inference(tmp_path, monkeypatch):
    manifest, output, originals = bundle(tmp_path)
    module = freezer()
    opened = []
    real_open = zipfile.ZipFile.open

    def test_only(self, name, *args, **kwargs):
        opened.append(name.filename if isinstance(name, zipfile.ZipInfo) else name)
        assert opened[-1] == 'test.jsonl'
        return real_open(self, name, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, 'open', test_only)
    result = module.freeze_evaluation(manifest, output, per_dataset=2, seed=17)
    actual = samples(output)
    assert len(actual) == 16
    assert set(r['dataset'] for r in actual) == set(NAMES)
    for name in NAMES:
        expected = sorted(originals[name], key=lambda r: (
            hashlib.sha256(f"17\0{name}\0{r['record_id']}".encode()).hexdigest(), r['record_id']))[:2]
        chosen = [r for r in actual if r['dataset'] == name]
        assert [r['record_id'] for r in chosen] == [r['record_id'] for r in expected]
        for frozen, original in zip(chosen, expected):
            assert frozen['row'] == original
            assert frozen['inference_messages'] == original['messages'][:2]
            assert 'SECRET TARGET' not in json.dumps(frozen['inference_messages'])
            assert frozen['eligibility_status'] == 'pending_review'
            assert frozen['source']['archive_sha256'] == sha(manifest.parent / (name + '.zip'))
            assert frozen['source']['member'] == 'test.jsonl'
            assert frozen['source']['line_number'] == originals[name].index(original) + 1
            assert frozen['source']['row_sha256']
    assert opened == ['test.jsonl'] * 8
    lock = json.loads((output / 'lock.json').read_text())
    assert lock == result
    assert lock['manifest_sha256'] == sha(manifest)
    assert lock['samples_sha256'] == sha(output / 'samples.jsonl')
    assert lock['training_approved'] is False
    assert lock['baseline_executed'] is False
    assert lock['semantic_ground_truth'] is False
    assert lock['status'] == 'frozen_evaluation_candidate'
    assert lock['tokenizer'] == json.loads(manifest.read_text())['tokenizer']
    assert lock['sampling']['per_dataset'] == 2
    assert lock['sampling']['seed'] == 17
    assert lock['datasets']['code-analysis']['selected_record_ids']
    assert lock['datasets']['code-analysis']['tokenizer_provenance'] == 'fixture tokenizer provenance'
    assert lock['verification']['row_schema_and_counts'] == 'test_only'


def test_repeat_is_byte_deterministic_and_small_test_reports_denominator(tmp_path):
    manifest, output, _ = bundle(tmp_path, count=2)
    module = freezer()
    first = module.freeze_evaluation(manifest, output)
    second_path = tmp_path / 'second'
    second = module.freeze_evaluation(manifest, second_path)
    assert first == second
    assert (output / 'samples.jsonl').read_bytes() == (second_path / 'samples.jsonl').read_bytes()
    for stats in first['datasets'].values():
        assert stats['available_test'] == stats['selected'] == stats['denominator'] == 2
        assert stats['limited_test'] is True
    assert first['sampling']['algorithm'] == 'sha256(seed\\0dataset\\0record_id), ascending min-k per dataset'


@pytest.mark.parametrize('change', [
    lambda s: s['datasets'].pop(NAMES[-1]),
    lambda s: s['build_stats'].pop(NAMES[-1]),
    lambda s: s['build_stats'][NAMES[-1]].update(sha256='0' * 64),
    lambda s: s['build_stats'][NAMES[-1]].pop('sha256'),
    lambda s: s['build_stats'][NAMES[0]].update(archive='../outside.zip'),
    lambda s: s['datasets'][NAMES[0]].update(sources=['other.zip']),
    lambda s: s['datasets'][NAMES[0]].update(records=99),
    lambda s: s['build_stats'][NAMES[0]].update(accepted=99),
    lambda s: s['build_stats'][NAMES[0]]['splits'].update(train=8),
    lambda s: s['datasets'][NAMES[0]]['splits'].update(test=True),
])
def test_invalid_manifest_or_hash_never_publishes(tmp_path, change):
    manifest, output, _ = bundle(tmp_path)
    edit_manifest(manifest, change)
    with pytest.raises(ValueError):
        freezer().freeze_evaluation(manifest, output)
    assert not output.exists()
    assert set(tmp_path.iterdir()) == {manifest.parent}


@pytest.mark.parametrize('mode', ['duplicate', 'missing', 'extra', 'traversal'])
def test_zip_members_must_be_exact_unique_split_names(tmp_path, mode):
    def members(name, entries):
        if name != NAMES[-1]:
            return entries
        if mode == 'duplicate':
            return entries + [entries[-1]]
        if mode == 'missing':
            return entries[:-1]
        if mode == 'traversal':
            return entries + [('../payload.py', 'raise RuntimeError()')]
        return entries + [('payload.py', 'raise RuntimeError()')]

    manifest, output, _ = bundle(tmp_path, members=members)
    with pytest.raises(ValueError, match='members'):
        freezer().freeze_evaluation(manifest, output)
    assert not output.exists()


@pytest.mark.parametrize('mode', ['empty', 'duplicate_id', 'wrong_split', 'bad_messages',
                                 'no_assistant', 'assistant_first', 'bad_metadata',
                                 'bad_id', 'bad_token_count', 'non_object', 'bad_json', 'count'])
def test_invalid_test_rows_including_unselected_rows_fail_closed(tmp_path, mode):
    def mutate(name, rows):
        if name != NAMES[-1]:
            return
        if mode == 'empty':
            rows.clear()
        elif mode == 'duplicate_id':
            rows[-1]['record_id'] = rows[0]['record_id']
        elif mode == 'wrong_split':
            rows[-1]['split'] = 'train'
        elif mode == 'bad_messages':
            rows[-1]['messages'][1]['content'] = None
        elif mode == 'no_assistant':
            rows[-1]['messages'].pop()
        elif mode == 'assistant_first':
            rows[-1]['messages'].reverse()
        elif mode == 'bad_metadata':
            rows[-1]['metadata'] = []
        elif mode == 'bad_id':
            rows[-1]['record_id'] = ''
        elif mode == 'bad_token_count':
            rows[-1]['token_count'] = True
        elif mode == 'non_object':
            rows[-1] = []

    def members(name, entries):
        if name == NAMES[-1] and mode in ('bad_json', 'count'):
            entries[-1] = ('test.jsonl', entries[-1][1] + ('{broken\n' if mode == 'bad_json' else json.dumps(row(name, 99)) + '\n'))
        return entries

    manifest, output, _ = bundle(tmp_path, mutate=mutate, members=members)
    with pytest.raises(ValueError):
        freezer().freeze_evaluation(manifest, output, per_dataset=1)
    assert not output.exists()
    assert set(tmp_path.iterdir()) == {manifest.parent}


def test_refuses_existing_output_even_when_empty(tmp_path):
    manifest, output, _ = bundle(tmp_path)
    output.mkdir()
    with pytest.raises(FileExistsError):
        freezer().freeze_evaluation(manifest, output)
    assert list(output.iterdir()) == []


@pytest.mark.parametrize('kwargs', [{'per_dataset': 0}, {'per_dataset': -1},
                                   {'per_dataset': True}, {'per_dataset': 1.5},
                                   {'seed': True}, {'seed': '42'}])
def test_invalid_sampling_arguments(tmp_path, kwargs):
    manifest, output, _ = bundle(tmp_path)
    with pytest.raises(ValueError):
        freezer().freeze_evaluation(manifest, output, **kwargs)
    assert not output.exists()


@pytest.mark.parametrize('target', ['manifest', 'archive'])
def test_full_final_hash_recheck_catches_late_changes_and_cleans_stage(tmp_path, monkeypatch, target):
    manifest, output, _ = bundle(tmp_path)
    module = freezer()
    real_open = zipfile.ZipFile.open

    def mutate_after_initial_hashes(self, name, *args, **kwargs):
        if name == 'test.jsonl' and Path(self.filename).name.startswith(NAMES[-1] + '.zip'):
            changed = manifest if target == 'manifest' else manifest.parent / (NAMES[0] + '.zip')
            with changed.open('ab') as stream:
                stream.write(b' ')
        return real_open(self, name, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, 'open', mutate_after_initial_hashes)
    with pytest.raises(ValueError, match='SHA256'):
        module.freeze_evaluation(manifest, output)
    assert not output.exists()
    assert set(tmp_path.iterdir()) == {manifest.parent}


def test_cli_freezes_only_synthetic_bundle(tmp_path):
    manifest, output, _ = bundle(tmp_path, count=1)
    module = freezer()
    result = subprocess.run([sys.executable, module.__file__, str(manifest), str(output),
                             '--per-dataset', '3', '--seed', '5'],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    lock = json.loads(result.stdout)
    assert lock['sampling']['seed'] == 5
    assert lock['sampling']['per_dataset'] == 3
    assert len(samples(output)) == 8


def test_every_archive_is_hashed_before_reads_and_again_before_publish(tmp_path, monkeypatch):
    manifest, output, _ = bundle(tmp_path)
    module = freezer()
    real_hash, real_open = module._sha256, zipfile.ZipFile.open
    calls = []

    def track_hash(path):
        calls.append(Path(path).name)
        return real_hash(path)

    def check_preverified(self, name, *args, **kwargs):
        assert all(calls.count(n + '.zip') == 1 for n in NAMES)
        assert not output.exists()
        return real_open(self, name, *args, **kwargs)

    monkeypatch.setattr(module, '_sha256', track_hash)
    monkeypatch.setattr(zipfile.ZipFile, 'open', check_preverified)
    module.freeze_evaluation(manifest, output)
    assert all(calls.count(n + '.zip') == 2 for n in NAMES)
    assert calls[-1] == 'manifest.json'


def test_selection_is_independent_of_test_row_order(tmp_path):
    first_root, second_root = tmp_path / 'first', tmp_path / 'second'
    first_root.mkdir()
    second_root.mkdir()
    manifest, output, _ = bundle(first_root, count=15)
    other_manifest, other_output, _ = bundle(second_root, count=15,
                                              mutate=lambda name, rows: rows.reverse())
    module = freezer()
    first = module.freeze_evaluation(manifest, output, per_dataset=3, seed=-7)
    second = module.freeze_evaluation(other_manifest, other_output, per_dataset=3, seed=-7)
    assert {n: s['selected_record_ids'] for n, s in first['datasets'].items()} == {
        n: s['selected_record_ids'] for n, s in second['datasets'].items()}


def test_late_existing_output_is_preserved(tmp_path, monkeypatch):
    manifest, output, _ = bundle(tmp_path)
    module = freezer()
    real_hash = module._sha256

    def create_competing_output(path):
        if Path(path) == manifest:
            output.mkdir()
            (output / 'owner.txt').write_text('belongs to another caller')
        return real_hash(path)

    monkeypatch.setattr(module, '_sha256', create_competing_output)
    with pytest.raises(FileExistsError):
        module.freeze_evaluation(manifest, output)
    assert (output / 'owner.txt').read_text() == 'belongs to another caller'
    assert set(tmp_path.iterdir()) == {manifest.parent, output}


@pytest.mark.parametrize('failure', ['samples.jsonl', 'lock.json'])
def test_staged_write_failure_cleans_up_without_publishing(tmp_path, monkeypatch, failure):
    manifest, output, _ = bundle(tmp_path)
    module = freezer()
    real_open = Path.open

    def fail_stage(self, mode='r', *args, **kwargs):
        if self.name == failure and mode in ('x', 'w'):
            raise OSError('synthetic disk failure')
        return real_open(self, mode, *args, **kwargs)

    monkeypatch.setattr(Path, 'open', fail_stage)
    with pytest.raises(OSError, match='synthetic disk failure'):
        module.freeze_evaluation(manifest, output)
    assert set(tmp_path.iterdir()) == {manifest.parent}


@pytest.mark.parametrize('payload', ['{"record_id":"a","record_id":"b"}\n',
                                     '{"token_count":NaN}\n', '{"token_count":Infinity}\n'])
def test_ambiguous_or_nonstandard_json_is_rejected(tmp_path, payload):
    def members(name, entries):
        if name == NAMES[-1]:
            entries[-1] = ('test.jsonl', payload)
        return entries

    manifest, output, _ = bundle(tmp_path, members=members)
    with pytest.raises(ValueError):
        freezer().freeze_evaluation(manifest, output)
    assert not output.exists()


def test_later_conversation_turns_remain_scoring_only(tmp_path):
    def mutate(name, rows):
        for item in rows:
            item['messages'].extend([
                {'role': 'user', 'content': 'Follow-up mentions SECRET TARGET'},
                {'role': 'assistant', 'content': 'SECOND TARGET'},
            ])

    manifest, output, originals = bundle(tmp_path, count=1, mutate=mutate)
    freezer().freeze_evaluation(manifest, output)
    for item in samples(output):
        assert item['row'] == originals[item['dataset']][0]
        assert len(item['inference_messages']) == 2
        assert 'TARGET' not in json.dumps(item['inference_messages'])


@pytest.mark.parametrize('tool_form',['turn','tool_calls','function_call'])
def test_tool_conversations_are_not_frozen_as_plain_corpus_inputs(tmp_path,tool_form):
    def mutate(name,rows):
        if name==NAMES[0]:
            if tool_form=='turn':rows[0]['messages'].append({'role':'tool','content':'tool output'})
            else:rows[0]['messages'][2][tool_form]=[{'name':'unsafe_tool'}]
    manifest,output,_=bundle(tmp_path,mutate=mutate)
    with pytest.raises(ValueError,match='tool'):
        freezer().freeze_evaluation(manifest,output)
    assert not output.exists()


def test_inference_messages_contain_only_role_and_content(tmp_path):
    def mutate(name,rows):
        for item in rows:
            item['messages'][1]['target']='SECRET TARGET embedded in extra field'
            item['messages'][0]['metadata']={'scoring_answer':'SECRET TARGET'}
    manifest,output,originals=bundle(tmp_path,count=1,mutate=mutate)
    freezer().freeze_evaluation(manifest,output)
    for item in samples(output):
        assert item['row']==originals[item['dataset']][0]
        assert all(set(m)=={'role','content'} for m in item['inference_messages'])
        assert 'TARGET' not in json.dumps(item['inference_messages'])


def test_transient_source_replacement_cannot_change_frozen_sample_content(tmp_path,monkeypatch):
    manifest,output,originals=bundle(tmp_path,count=1)
    module=freezer();original_select=module._select
    original_path=manifest.parent/(NAMES[0]+'.zip')
    archive_bytes=original_path.read_bytes()
    def transient(source,name,*args):
        if name!=NAMES[0]:return original_select(source,name,*args)
        with zipfile.ZipFile(original_path) as z:contents={n:z.read(n) for n in z.namelist()}
        data=json.loads(contents['test.jsonl']);data['messages'][2]['content']='INJECTED DIFFERENT TARGET'
        contents['test.jsonl']=json.dumps(data).encode()+b'\n'
        with zipfile.ZipFile(original_path,'w') as z:
            for member,value in contents.items():z.writestr(member,value)
        try:return original_select(source,name,*args)
        finally:original_path.write_bytes(archive_bytes)
    monkeypatch.setattr(module,'_select',transient)
    module.freeze_evaluation(manifest,output)
    first=next(item for item in samples(output) if item['dataset']==NAMES[0])
    assert first['row']==originals[NAMES[0]][0]
