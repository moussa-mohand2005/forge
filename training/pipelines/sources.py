"""Read data without extracting archives or executing downloaded code."""
import io
import json
import sqlite3
import tarfile
import zipfile
from itertools import zip_longest
from pathlib import Path


def split_name(name):
    name = Path(name).name.lower()
    if 'test' in name: return 'test'
    if 'valid' in name or 'eval' in name or 'dev' in name: return 'validation'
    return 'train'


def json_lines(stream):
    for line in stream:
        if not line.strip(): continue
        try:
            row = json.loads(line)
            if not isinstance(row, dict): raise ValueError('Expected an object')
            yield row
        except (ValueError, UnicodeError):
            yield {'_error': 'invalid_json_record'}


def read(source, path):
    path = Path(path)
    if source.startswith('codesearchnet') or source == 'swe-gym':
        import pyarrow.parquet as pq
        for batch in pq.ParquetFile(path).iter_batches(batch_size=128):
            for row in batch.to_pylist(): yield row, 'train'
    elif source.startswith('codereviewer'):
        with zipfile.ZipFile(path) as archive:
            for name in sorted(archive.namelist()):
                if name.endswith('.jsonl'):
                    with archive.open(name) as stream:
                        for row in json_lines(stream): yield row, split_name(name)
    elif source == 'methods2test':
        for name in ('train', 'eval', 'test'):
            with tarfile.open(path / 'dataset' / (name + '.tar.bz2'), 'r|bz2') as archive:
                for member in archive:
                    if not member.isfile() or not member.name.endswith('.json'): continue
                    if member.size > 2_000_000:
                        yield {'_error': 'oversized_member'}, split_name(name)
                        continue
                    with archive.extractfile(member) as stream:
                        try: row = json.load(stream)
                        except (ValueError, UnicodeError): row = {'_error': 'invalid_json_record'}
                    yield row if isinstance(row, dict) else {'_error': 'invalid_schema'}, split_name(name)
    elif source == 'nl2bash':
        with (path / 'data/bash/all.nl').open(encoding='utf-8') as nl, (path / 'data/bash/all.cm').open(encoding='utf-8') as cm:
            for instruction, command in zip_longest(nl, cm):
                if instruction is None or command is None:
                    raise ValueError('NL2Bash aligned files have different row counts')
                yield {'instruction': instruction, 'command': command}, None
    elif source == 'cvefixes':
        if path.suffix not in ('.db', '.sqlite', '.sqlite3'):
            raise ValueError('CVEfixes requires a prepared SQLite database; raw ZIP/SQL is never executed by this pipeline. Prepare the database in Colab first.')
        connection = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute('PRAGMA query_only=ON')
            connection.execute('PRAGMA trusted_schema=OFF')
            query = '''SELECT f.file_change_id, m.method_change_id,
                m.code AS code_before, f.programming_language, f.old_path,
                x.repo_url, x.hash, c.cve_id, c.description,
                m.name AS method_name, m.signature AS method_signature,
                m.start_line, m.end_line, m.token_count
                FROM method_change m
                JOIN file_change f ON m.file_change_id=f.file_change_id
                JOIN fixes x ON f.hash=x.hash
                JOIN cve c ON c.cve_id=x.cve_id
                WHERE CAST(m.before_change AS TEXT)='True'
                ORDER BY x.repo_url, x.hash, c.cve_id, f.file_change_id,
                m.method_change_id'''
            for row in connection.execute(query): yield dict(row), None
        finally: connection.close()
    else:
        raise ValueError('Unsupported source: ' + source)
