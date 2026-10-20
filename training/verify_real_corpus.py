"""Independent non-executing validation of the prepared Colab data bundle."""
import ast
import hashlib
import json
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parent / 'real-data'


def verify():
    manifest = json.loads((ROOT/'prepared/manifest.json').read_text(encoding='utf-8'))
    ids, inputs, repo_splits, counts = set(), set(), {}, {}
    for split in ['train','validation','test']:
        path = ROOT/'prepared'/f'{split}.jsonl'
        rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        assert rows, f'Empty {split}'
        counts[split] = len(rows)
        for row in rows:
            assert row['split'] == split
            assert row['id'] not in ids, 'Duplicate identity across splits'
            ids.add(row['id'])
            assert [m['role'] for m in row['messages']] == ['system','user','assistant']
            assert all(isinstance(m['content'],str) and m['content'].strip() for m in row['messages'])
            source, target = row['messages'][1]['content'], row['messages'][2]['content']
            normalized = re.sub(r'\s+', ' ', source).strip()
            assert normalized not in inputs, 'Duplicate normalized input'
            inputs.add(normalized)
            provenance = row['provenance']
            repo = provenance['repo'].lower()
            assert repo not in repo_splits or repo_splits[repo] == split, 'Repository leakage'
            repo_splits[repo] = split
            assert re.fullmatch('[a-f0-9]{40}', provenance['commit'])
            evidence = provenance['license']
            assert evidence['commit'] == provenance['commit']
            assert evidence['spdx_candidate'] in ['MIT','Apache-2.0','BSD-2-Clause','BSD-3-Clause']
            raw_license = (ROOT/evidence['evidence_file']).read_bytes()
            assert hashlib.sha256(raw_license).hexdigest() == evidence['sha256']
            if row['task'] == 'documentation':
                code = source.split('```python\n',1)[1].rsplit('\n```',1)[0]
                tree = ast.parse(code)
                assert ast.get_docstring(tree.body[0]) is None, 'Docstring leaked into input'
                assert target not in code, 'Target leaked into input'
            elif row['task'] == 'bug_fix':
                assert target.startswith('diff --git ') and '\n@@ ' in target
            else: raise AssertionError('Unexpected task')
    assert counts == manifest['splits']
    assert len(ids) == manifest['accepted_count']
    with zipfile.ZipFile(ROOT/'forge-real-data-pilot.zip') as archive:
        assert archive.testzip() is None
        for split in counts:
            assert archive.read(f'{split}.jsonl') == (ROOT/'prepared'/f'{split}.jsonl').read_bytes()
    result = {'status':'passed', 'rows':len(ids), 'repositories':len(repo_splits), 'splits':counts,
              'checks':['JSON messages', 'exact deduplication', 'repository split separation', 'license evidence hashes',
                        'Python syntax', 'docstring removal', 'patch envelope', 'zip integrity'],
              'not_checked':['execution correctness','near-duplicate fork detection','file-specific license overrides',
                             'all secrets/PII','Qwen token lengths','public benchmark contamination']}
    (ROOT/'prepared/verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))


if __name__ == '__main__': verify()
