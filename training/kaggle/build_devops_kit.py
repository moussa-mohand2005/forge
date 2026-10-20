"""Package trusted runtime and pinned Bash data, without reading Test."""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SOURCE_SHA = 'b8b21a362d8979e7d206f5d18d0c8394b197c6a0c2abeff6b1c55adcafce9f2d'
SPLIT_HASHES = {
    'train': 'e1c5cd7de5cc4590eb80ea68f90716a3544ea2a23010c7cf42b5076daa996a9b',
    'validation': '080ade6813a15f4d07ffbe21ca471c2c42355a3155925af74336a5d04bb50c0d',
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def build_kit(destination):
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    source = ROOT / 'datasets/training-overlap-screened-20261013/devops-training-ready.zip'
    if sha(source.read_bytes()) != SOURCE_SHA:
        raise ValueError('DevOps source archive changed')
    with zipfile.ZipFile(source) as archive:
        payload = {split + '.jsonl': archive.read(split + '.jsonl') for split in SPLIT_HASHES}
    for split, fingerprint in SPLIT_HASHES.items():
        if sha(payload[split + '.jsonl']) != fingerprint:
            raise ValueError('DevOps split changed')
    for relative in ('training/eligibility.py', 'training/training_format.py',
                     'training/kaggle/debugging_data.py', 'training/kaggle/debugging_checkpoint.py'):
        payload[relative] = (ROOT / relative).read_bytes()
    payload['training/kaggle/train_devops_ddp.py'] = (
        ROOT / 'training/kaggle/train_debugging_ddp.py').read_bytes()
    payload['training/__init__.py'] = b''
    payload['training/kaggle/__init__.py'] = b''
    manifest = {
        'kind': 'forge-devops-kaggle-v1', 'scope': 'NL2Bash command generation only',
        'counts': {'train': 10036, 'validation': 1270},
        'source_archive_sha256': SOURCE_SHA, 'source_hashes': SPLIT_HASHES,
        'tokenizer_hashes': json.loads((ROOT / 'docs/pre-finetuning-profile-overlap-20261013/profile.json').read_text(encoding='utf-8'))['tokenizer']['files'],
        'files': {name: sha(raw) for name, raw in payload.items()},
        'test_read': False, 'training_executed': False,
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'x', zipfile.ZIP_DEFLATED) as archive:
        for name, raw in payload.items():
            archive.writestr(name, raw)
        archive.writestr('manifest.json', json.dumps(manifest, sort_keys=True, indent=2).encode())
    return destination


if __name__ == '__main__':
    path = build_kit(ROOT / 'datasets/devops-kaggle-20261016/forge-devops-kaggle-v1.zip')
    with zipfile.ZipFile(path) as archive:
        print('MANIFEST_SHA256:', sha(archive.read('manifest.json')))
    print('ZIP_SHA256:', sha(path.read_bytes()))
    print(path)
