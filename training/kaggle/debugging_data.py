"""Pinned Debugging inputs; never parse Test or execute dataset code."""
import hashlib
import json
from pathlib import Path
import zipfile

from training.eligibility import eligible_for_training
from training.training_format import format_example

ARCHIVE_SHA = '337bd7ce05d2f5714f359974b2c2c99969767c2caae6be2263170c37b09e9724'
SPLIT_HASHES = {
    'train': 'a511ce5ef7f9ce626f1e679cff8dc594111b552099e93a3a8c0e163167f1b195',
    'validation': '468d0f2aa83064d153cdd0807541e00a088f3a9a53d27772b87acba3d96b0e0d',
}
COUNTS = {'train': 756, 'validation': 31}


def sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def discover_source(root, *, hashes=None, archive_hash=ARCHIVE_SHA):
    root = Path(root)
    archives = sorted(root.rglob('debugging-training-ready.zip'))
    for path in archives:
        if sha256(path) != archive_hash:
            raise ValueError('Debugging archive hash mismatch: ' + str(path))
    if archives:
        return archives[0]  # Identical pinned representations are equivalent.
    hashes = SPLIT_HASHES if hashes is None else hashes
    folders = []
    for train in sorted(root.rglob('train.jsonl')):
        if all((train.parent / (s + '.jsonl')).is_file() and
               sha256(train.parent / (s + '.jsonl')) == digest for s, digest in hashes.items()):
            folders.append(train.parent)
    if not folders:
        raise FileNotFoundError('Ajoutez Forge Debugging Training aux Inputs (ZIP original ou fichiers extraits).')
    return folders[0]


def load_rows(source, *, hashes=None, counts=None):
    hashes = SPLIT_HASHES if hashes is None else hashes
    counts = COUNTS if counts is None else counts
    source = Path(source)
    if source.is_file():
        with zipfile.ZipFile(source) as bundle:
            if sorted(bundle.namelist()) != ['test.jsonl', 'train.jsonl', 'validation.jsonl']:
                raise ValueError('Unexpected or duplicate archive members')
            raw = {s: bundle.read(s + '.jsonl') for s in ('train', 'validation')}
    else:
        raw = {s: (source / (s + '.jsonl')).read_bytes() for s in ('train', 'validation')}
    result = {}
    seen = set()
    for split, content in raw.items():
        if hashlib.sha256(content).hexdigest() != hashes[split]:
            raise ValueError(split + ' hash mismatch')
        rows = [json.loads(line) for line in content.decode('utf-8').splitlines()]
        if len(rows) != counts[split]:
            raise ValueError('Split count mismatch')
        for row in rows:
            if row.get('split') != split or not eligible_for_training(row):
                raise ValueError('Unusable source row/split')
            rid = row.get('record_id')
            if not isinstance(rid, str) or not rid or rid in seen:
                raise ValueError('Missing/duplicate record identity')
            seen.add(rid)
        result[split] = rows
    return result


def encode_rows(rows, tokenizer):
    return {split: [format_example(row, tokenizer, max_tokens=2048) for row in values]
            for split, values in rows.items()}
