import hashlib
import json
import zipfile


def test_devops_kit_pins_payloads_and_excludes_test(tmp_path):
    from training.kaggle.build_devops_kit import build_kit
    path = build_kit(tmp_path / 'kit.zip')
    with zipfile.ZipFile(path) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        assert manifest['counts'] == {'train': 10036, 'validation': 1270}
        assert 'test.jsonl' not in archive.namelist()
        assert set(archive.namelist()) == set(manifest['files']) | {'manifest.json'}
        for name, fingerprint in manifest['files'].items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == fingerprint
        namespace = {}
        exec(archive.read('training/kaggle/train_devops_ddp.py'), namespace)
        assert namespace['rank_device']({'WORLD_SIZE': '2', 'LOCAL_RANK': '1', 'RANK': '1'}) == 1
        assert namespace['trainer_options']('/output', {'epochs': 1, 'learning_rate': 1e-4, 'seed': 42})['fp16']
    with __import__('pytest').raises(FileExistsError):
        build_kit(path)
