import json
import zipfile

import pytest


def source_row(index, split='train'):
    return {'record_id': str(index), 'split': split, 'messages': [
        {'role': 'system', 'content': 'system'},
        {'role': 'user', 'content': str(index)},
        {'role': 'assistant', 'content': 'answer'}]}


def fixture(tmp_path, *, changed=False, fragment=False, tokens=2):
    source = tmp_path / 'source.jsonl'
    rows = [source_row(1), source_row(2), source_row(3), source_row(4, 'test')]
    source.write_text(''.join(json.dumps(r)+'\n' for r in rows), encoding='utf-8')
    retained = dict(rows[1], token_count=tokens, prepared_for_training=True)
    if changed:
        retained['messages'] = [{'role': 'user', 'content': 'changed'}]
    cache = tmp_path / 'trusted-worker-output.jsonl'
    cache.write_text(json.dumps(retained)+'\n'+('{"record_id":' if fragment else ''), encoding='utf-8')
    return source, cache


def test_recovery_reuses_committed_prefix_and_recounts_each_split_tail(tmp_path):
    from training.recover_preparation import recover_archive
    source, cache = fixture(tmp_path, fragment=True)
    seen = []
    def count(messages):
        seen.append(messages[1]['content'])
        return 2
    output = tmp_path / 'result.zip'
    result = recover_archive(source, output, [cache], token_counter=count, max_tokens=4)
    assert seen == ['3', '4']
    assert result['processed'] == 4
    assert result['accepted'] == 3
    assert result['rejected'] == {'token_budget_exceeded': 1}
    assert result['recovered_records'] == 1
    with zipfile.ZipFile(output) as archive:
        assert [json.loads(r)['record_id'] for r in archive.read('train.jsonl').splitlines()] == ['2', '3']
        assert [json.loads(r)['record_id'] for r in archive.read('test.jsonl').splitlines()] == ['4']


@pytest.mark.parametrize('kwargs', [{'changed': True}, {'tokens': 5}])
def test_recovery_rejects_changed_or_over_budget_checkpoint(tmp_path, kwargs):
    from training.recover_preparation import recover_archive
    source, cache = fixture(tmp_path, **kwargs)
    output = tmp_path / 'result.zip'
    with pytest.raises(ValueError):
        recover_archive(source, output, [cache], token_counter=lambda _: 2, max_tokens=4)
    assert not output.exists()


def test_recovery_requires_all_checkpoint_rows_to_exist_in_source(tmp_path):
    from training.recover_preparation import recover_archive
    source, cache = fixture(tmp_path)
    source.write_text(json.dumps(source_row(3))+'\n', encoding='utf-8')
    with pytest.raises(ValueError):
        recover_archive(source, tmp_path/'result.zip', [cache], token_counter=lambda _: 2, max_tokens=4)


def test_recovery_never_overwrites_existing_output(tmp_path):
    from training.recover_preparation import recover_archive
    source, cache = fixture(tmp_path)
    output = tmp_path/'result.zip'
    output.write_bytes(b'preserve')
    with pytest.raises(FileExistsError):
        recover_archive(source, output, [cache], token_counter=lambda _: 2, max_tokens=4)
    assert output.read_bytes() == b'preserve'


def test_batched_recovery_preserves_independent_split_tails_and_budget(tmp_path):
    from training.recover_preparation import recover_archive
    source = tmp_path/'source.jsonl'
    rows = [source_row(n) for n in range(1, 36)] + [source_row(36, 'test'), source_row(37, 'test')]
    source.write_text(''.join(json.dumps(r)+'\n' for r in rows), encoding='utf-8')
    cache = tmp_path/'trusted.jsonl'
    cached = [dict(rows[1], token_count=2, prepared_for_training=True),
              dict(rows[35], token_count=2, prepared_for_training=True)]
    cache.write_text(''.join(json.dumps(r)+'\n' for r in cached), encoding='utf-8')
    def batch(messages):
        return [5 if m[1]['content'] in ('5', '37') else 2 for m in messages]
    output = tmp_path/'result.zip'
    stats = recover_archive(source, output, [cache], batch_counter=batch, max_tokens=4)
    assert stats['processed'] == 37
    assert stats['accepted'] == 34
    assert stats['recovered_records'] == 2
    assert stats['rejected'] == {'token_budget_exceeded': 3}
    with zipfile.ZipFile(output) as archive:
        train = [json.loads(r)['record_id'] for r in archive.read('train.jsonl').splitlines()]
        assert len(train) == 33
        assert train[0] == '2' and train[-1] == '35' and '5' not in train
        assert [json.loads(r)['record_id'] for r in archive.read('test.jsonl').splitlines()] == ['36']


def test_cli_rejects_stats_collision_before_publishing_archive(tmp_path, monkeypatch):
    import sys
    from training.recover_preparation import main
    source, cache = fixture(tmp_path)
    output = tmp_path/'result.zip'
    stats = output.with_suffix('.stats.json')
    stats.write_text('preserve', encoding='utf-8')
    monkeypatch.setattr(sys, 'argv', ['recover', str(source), str(output),
                                    '--recovery-file', str(cache), '--tokenizer', str(tmp_path)])
    with pytest.raises(FileExistsError):
        main()
    assert not output.exists()
    assert stats.read_text(encoding='utf-8') == 'preserve'
