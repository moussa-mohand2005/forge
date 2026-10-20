"""Independent structural checks: python -m training.pipelines.verify OUTPUT."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile


def _verify_prepared(directory):
    manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
    ids, repos, counts = set(), {}, {}
    for split in ('train', 'validation', 'test'):
        path = directory / f'{split}.jsonl'
        rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
        counts[split] = len(rows)
        for row in rows:
            if row.get('split') != split or row.get('id') in ids:
                raise ValueError('Prepared bundle identity or split mismatch')
            ids.add(row['id'])
            if [message.get('role') for message in row.get('messages', [])] != ['system', 'user', 'assistant']:
                raise ValueError('Invalid prepared message schema')
            if any(not isinstance(message.get('content'), str) or not message['content'].strip() for message in row['messages']):
                raise ValueError('Empty prepared message')
            provenance = row.get('provenance', {})
            repo = str(provenance.get('repo', '')).lower()
            if repo in repos and repos[repo] != split:
                raise ValueError('Prepared repository split leakage')
            repos[repo] = split
            license_info = provenance.get('license', {})
            evidence_name = license_info.get('evidence_file', '')
            evidence = directory / evidence_name
            if not evidence.is_file():
                evidence = directory.parent / evidence_name
            if not evidence.is_file() or hashlib.sha256(evidence.read_bytes()).hexdigest() != license_info.get('sha256'):
                raise ValueError('Prepared license evidence mismatch')
    if counts != manifest.get('splits') or len(ids) != manifest.get('accepted_count'):
        raise ValueError('Prepared manifest counts mismatch')
    archive_path = directory / 'forge-real-data-pilot.zip'
    if archive_path.is_file():
        with zipfile.ZipFile(archive_path) as archive:
            if archive.testzip() is not None:
                raise ValueError('Prepared ZIP is corrupt')
            for split in ('train', 'validation', 'test'):
                if archive.read(f'{split}.jsonl') != (directory / f'{split}.jsonl').read_bytes():
                    raise ValueError('Prepared ZIP content mismatch')
    return {'rows': len(ids), 'groups': len(repos), 'verification_mode': 'prepared_bundle', 'structural_verification': 'passed'}


def verify(directory):
    directory = Path(directory)
    if (directory / 'manifest.json').is_file() and not (directory / 'report.json').is_file():
        return _verify_prepared(directory)
    report = json.loads((directory/'report.json').read_text(encoding='utf-8'))
    inputs, groups, counts = set(), {}, {}
    for file in sorted(directory.glob('*/*.jsonl')):
        split = file.stem
        if split not in ('train','validation','test'): raise ValueError('Unknown split')
        count = 0
        with file.open(encoding='utf-8') as stream:
            for line in stream:
                row=json.loads(line)
                if row['split'] != split or row['agent'] != file.parent.name: raise ValueError('Routing mismatch')
                if row['upstream_split'] == 'test' and split != 'test': raise ValueError('Upstream test leakage')
                if row['upstream_split'] == 'validation' and split == 'train': raise ValueError('Upstream validation leakage')
                if [m['role'] for m in row['messages']] != ['system','user','assistant']: raise ValueError('Invalid chat schema')
                if any(not isinstance(m['content'],str) or not m['content'].strip() for m in row['messages']): raise ValueError('Empty content')
                hashed=hashlib.sha256(row['messages'][1]['content'].replace('\r\n','\n').strip().encode()).hexdigest()
                if hashed != row['input_hash']: raise ValueError('Input hash mismatch')
                if hashed in inputs: raise ValueError('Duplicate input')
                inputs.add(hashed)
                if row['group'] in groups and groups[row['group']] != split: raise ValueError('Repository group leakage')
                groups[row['group']]=split
                if row['token_count'] > report['config'].get('max_tokens',2048): raise ValueError('Oversized example')
                count+=1
        counts['accepted:'+file.parent.name+':'+split]=count
    expected={k:v for k,v in report['counts'].items() if k.startswith('accepted:')}
    if counts != expected: raise ValueError('Report counts mismatch')
    return {'rows':len(inputs),'groups':len(groups),'verification_mode':'pipeline_output','structural_verification':'passed',
            'note':'Does not independently recompute tokenizer counts or establish target correctness.'}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory')
    print(json.dumps(verify(parser.parse_args().directory),indent=2))
