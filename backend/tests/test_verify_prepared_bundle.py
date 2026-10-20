import json
import zipfile

import pytest


def make_bundle(tmp_path, *, token_count=4, split='train', prepared=True):
    source_manifest = tmp_path / 'candidate.json'
    source_manifest.write_text(json.dumps({
        'training_policy': {'license_review_required': False, 'max_tokens': 4, 'over_budget': 'drop'},
        'datasets': {'demo': {'records': 2}},
    }), encoding='utf-8')
    output_dir = tmp_path / 'prepared'
    output_dir.mkdir()
    row = {'record_id': 'one', 'split': split, 'token_count': token_count,
           'prepared_for_training': prepared,
           'messages': [{'role': 'system', 'content': 'system'},
                        {'role': 'user', 'content': 'question'},
                        {'role': 'assistant', 'content': 'answer'}]}
    with zipfile.ZipFile(output_dir / 'demo-training-ready.zip', 'w') as archive:
        archive.writestr('train.jsonl', json.dumps(row) + '\n')
        archive.writestr('validation.jsonl', '')
        archive.writestr('test.jsonl', '')
    return source_manifest, output_dir


def test_verified_bundle_manifest_passes_existing_gate(tmp_path):
    from training.verify_prepared_bundle import verify_bundle
    from training.validate_training_gate import validate_manifest
    source, output = make_bundle(tmp_path)
    report = verify_bundle(source, output, max_tokens=4)
    assert report['datasets']['demo']['records'] == 1
    assert report['datasets']['demo']['splits'] == {'train': 1, 'validation': 0, 'test': 0}
    assert report['datasets']['demo']['token_count']['maximum'] == 4
    assert len(report['build_stats']['demo']['sha256']) == 64
    manifest = output / 'manifest.json'
    manifest.write_text(json.dumps(report), encoding='utf-8')
    assert validate_manifest(manifest, max_tokens=4)['ready'] is True


@pytest.mark.parametrize('kwargs', [
    {'token_count': 5}, {'token_count': True}, {'token_count': -1},
    {'split': 'test'}, {'prepared': False},
])
def test_verifier_rejects_unsafe_or_unprepared_records(tmp_path, kwargs):
    from training.verify_prepared_bundle import verify_bundle
    source, output = make_bundle(tmp_path, **kwargs)
    with pytest.raises(ValueError):
        verify_bundle(source, output, max_tokens=4)


def test_verifier_requires_all_declared_archives(tmp_path):
    from training.verify_prepared_bundle import verify_bundle
    source, output = make_bundle(tmp_path)
    (output / 'demo-training-ready.zip').unlink()
    with pytest.raises(FileNotFoundError):
        verify_bundle(source, output, max_tokens=4)
