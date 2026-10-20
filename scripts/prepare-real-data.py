"""Download pinned public data. Never execute dataset code or deserialize pickle."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1] / 'training' / 'real-data'
SOURCES = {
    'swe-gym': ('SWE-Gym/SWE-Gym', ['data/train-00000-of-00001.parquet']),
    'codesearchnet-python': ('code-search-net/code_search_net', ['python/train-00000-of-00001.parquet']),
}


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={'User-Agent': 'Forge-research-data-preparation/1.0'})
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def download(source: str) -> dict:
    dataset, files = SOURCES[source]
    directory = ROOT / 'raw' / source
    directory.mkdir(parents=True, exist_ok=True)
    manifest_path = directory / 'source.json'
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    else:
        metadata = json.loads(fetch(f'https://huggingface.co/api/datasets/{dataset}'))
        manifest = {'dataset': dataset, 'revision': metadata['sha'], 'card_license': metadata.get('cardData', {}).get('license'), 'files': []}
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    revision = manifest['revision']
    card = directory / 'README.source.md'
    if not card.exists():
        card.write_bytes(fetch(f'https://huggingface.co/datasets/{dataset}/resolve/{revision}/README.md'))
    for filename in files:
        destination = directory / Path(filename).name
        previous = next((item for item in manifest['files'] if item['path'] == filename), None)
        if previous and destination.exists() and sha256(destination) == previous['sha256']:
            print(f'Verified cached {source}: {destination.name}', flush=True)
            continue
        url = f'https://huggingface.co/datasets/{dataset}/resolve/{revision}/{filename}'
        temporary = destination.with_suffix('.download')
        print(f'Downloading {source} at {revision}', flush=True)
        request = urllib.request.Request(url, headers={'User-Agent': 'Forge-research-data-preparation/1.0'})
        with urllib.request.urlopen(request, timeout=90) as response, temporary.open('wb') as output:
            total = 0
            while block := response.read(1024 * 1024):
                total += len(block)
                if total > 650 * 1024 * 1024:
                    raise ValueError('Source exceeds 650 MiB download safety cap')
                output.write(block)
        temporary.replace(destination)
        manifest['files'] = [item for item in manifest['files'] if item['path'] != filename]
        manifest['files'].append({'path': filename, 'url': url, 'bytes': destination.stat().st_size, 'sha256': sha256(destination)})
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        print(f'Downloaded {destination.stat().st_size:,} bytes: {source}', flush=True)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', choices=list(SOURCES), required=True)
    args = parser.parse_args()
    download(args.source)
