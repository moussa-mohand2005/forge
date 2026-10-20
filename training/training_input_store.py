"""Disk-backed, manifest-bound training inputs. Building a store never trains."""
import argparse
from collections import Counter
from functools import partial
import hashlib
import json
import math
from pathlib import Path
import shutil
import sqlite3
import tempfile
import zipfile

from training.eligibility import eligible_for_training
from training.training_format import collate_examples, format_example
from training.training_sampling import canonical_language, example_weight


def file_hash(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def build_input_store(manifest_path, plan, output):
    manifest_path, output = Path(manifest_path), Path(output)
    if output.exists():
        raise FileExistsError(output)
    manifest_bytes = manifest_path.read_bytes()
    manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
    if manifest_hash != plan['source_manifest_sha256']:
        raise ValueError('Manifest hash mismatch')
    manifest = json.loads(manifest_bytes)
    if set(manifest['datasets']) != set(plan['tasks']):
        raise ValueError('Sampling task inventory mismatch')
    output.parent.mkdir(parents=True, exist_ok=True)
    counts = {'train': 0, 'validation': 0}
    archives = {}
    with tempfile.TemporaryDirectory(prefix='.input-store-', dir=output.parent) as tmp:
        staging = Path(tmp) / 'store'
        staging.mkdir()
        database = staging / 'records.sqlite'
        connection = sqlite3.connect(database)
        try:
            connection.execute('CREATE TABLE records (split TEXT, idx INTEGER, dataset TEXT, record_id TEXT, payload TEXT, weight REAL, PRIMARY KEY(split,idx))')
            for name, declared in manifest['datasets'].items():
                if not name or any(c in name for c in '/\\:') or name in ('.', '..'):
                    raise ValueError('Unsafe archive name')
                archive = manifest_path.parent / (name + '-training-ready.zip')
                expected = manifest['build_stats'][name]['sha256']
                snapshot = Path(tmp) / 'snapshot.zip'
                shutil.copyfile(archive, snapshot)
                if file_hash(snapshot) != expected:
                    raise ValueError('Archive hash mismatch')
                buckets = Counter()
                weight_sum = 0.0
                with zipfile.ZipFile(snapshot) as bundle:
                    if sorted(bundle.namelist()) != ['test.jsonl', 'train.jsonl', 'validation.jsonl']:
                        raise ValueError('Archive member inventory mismatch')
                    for split in ('train', 'validation'):
                        observed = 0
                        with bundle.open(split + '.jsonl') as stream:
                            for line in stream:
                                row = json.loads(line)
                                observed += 1
                                if row.get('split') != split:
                                    raise ValueError('Row split mismatch')
                                if not eligible_for_training(row):
                                    if split == 'train':
                                        raise ValueError('Pending Train supervision')
                                    continue
                                weight = example_weight(plan, name, row) if split == 'train' else None
                                if split == 'train':
                                    meta = row.get('metadata') or {}
                                    language = canonical_language(meta.get('language') or meta.get('programming_language') or meta.get('lang'))
                                    buckets[language] += 1
                                    weight_sum += weight
                                    if not math.isfinite(weight) or weight <= 0:
                                        raise ValueError('Invalid sampling weight')
                                connection.execute('INSERT INTO records VALUES (?,?,?,?,?,?)',
                                                   (split, counts[split], name, row.get('record_id'),
                                                    json.dumps(row, ensure_ascii=False, separators=(',', ':')), weight))
                                counts[split] += 1
                        if observed != declared['splits'][split]:
                            raise ValueError('Split record count mismatch')
                expected_buckets = {k: v['records'] for k, v in plan['tasks'][name]['languages'].items()}
                if dict(buckets) != expected_buckets or not math.isclose(weight_sum, plan['tasks'][name]['probability'], rel_tol=1e-8, abs_tol=1e-10):
                    raise ValueError('Sampling inventory mismatch')
                if file_hash(archive) != expected:
                    raise ValueError('Source archive changed')
                archives[name] = expected
                snapshot.unlink()
                connection.commit()
        finally:
            connection.close()
        if file_hash(manifest_path) != manifest_hash:
            raise ValueError('Manifest changed')
        report = {'source_manifest_sha256': manifest_hash, 'sampling_plan_sha256': hashlib.sha256(
                  json.dumps(plan, sort_keys=True, separators=(',', ':')).encode()).hexdigest(),
                  'counts': counts, 'archives': archives, 'training_approved': False,
                  'database_sha256': file_hash(database), 'test_payloads_read': False,
                  'scope': 'Eligible Train/Validation only; formatting is lazy and checks tokens on every read. No training.'}
        (staging / 'store.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        (staging / 'sampling-plan.json').write_text(json.dumps(plan, indent=2), encoding='utf-8')
        if output.exists():
            raise FileExistsError(output)
        staging.rename(output)
    return report


class StoredDataset:
    """Map-style CPU dataset with lazy tokenization and read-only SQLite reads."""
    def __init__(self, folder, split, tokenizer):
        if split not in ('train', 'validation'):
            raise ValueError('Only Train/Validation supported')
        self.folder, self.split, self.tokenizer = Path(folder), split, tokenizer
        self.database = self.folder / 'records.sqlite'
        self.report = json.loads((self.folder / 'store.json').read_text(encoding='utf-8'))
        if file_hash(self.database) != self.report['database_sha256']:
            raise ValueError('Store database hash mismatch')
        self.length = self.report['counts'][split]
        self.weights = None
        if split == 'train':
            with self._connect() as connection:
                self.weights = [r[0] for r in connection.execute('SELECT weight FROM records WHERE split=? ORDER BY idx', (split,))]
            if len(self.weights) != self.length or not self.weights or any(not math.isfinite(w) or w <= 0 for w in self.weights):
                raise ValueError('Invalid Train weight inventory')

    def _connect(self):
        return sqlite3.connect(self.database.resolve().as_uri() + '?mode=ro', uri=True)

    def __len__(self):
        return self.length

    def __getitem__(self, index):
        if not 0 <= index < self.length:
            raise IndexError(index)
        with self._connect() as connection:
            item = connection.execute('SELECT payload FROM records WHERE split=? AND idx=?', (self.split, int(index))).fetchone()
        if item is None:
            raise ValueError('Missing indexed row')
        return format_example(json.loads(item[0]), self.tokenizer)


def make_loader(dataset, *, batch_size, pad_token_id, seed=42, epoch=0, draws=None):
    import torch
    from torch.utils.data import DataLoader, SequentialSampler, WeightedRandomSampler
    if type(batch_size) is not int or batch_size <= 0:
        raise ValueError('Positive batch size required')
    if dataset.split == 'train':
        if type(epoch) is not int or epoch < 0 or type(seed) is not int:
            raise ValueError('Invalid seed/epoch')
        count = len(dataset) if draws is None else draws
        if type(count) is not int or count <= 0:
            raise ValueError('Positive draw count required')
        sampler = WeightedRandomSampler(dataset.weights, count, replacement=True,
                                       generator=torch.Generator().manual_seed(seed + epoch))
    elif dataset.split == 'validation' and draws is None:
        sampler = SequentialSampler(dataset)
    else:
        raise ValueError('No Test or weighted holdout loader')
    return DataLoader(dataset, batch_size=batch_size, sampler=sampler, num_workers=0,
                      collate_fn=partial(collate_examples, pad_token_id=pad_token_id))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--sampling-plan', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build_input_store(args.manifest, json.loads(args.sampling_plan.read_text(encoding='utf-8')), args.output), indent=2))
