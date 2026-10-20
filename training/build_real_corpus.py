"""Build a provenance-preserving pilot without executing any downloaded code."""
from __future__ import annotations
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import urllib.error
import urllib.request
import zipfile

import pyarrow.parquet as pq
from cleaning import clean_documentation, clean_repair, corpus

ROOT = Path(__file__).resolve().parent / 'real-data'


def license_kind(text):
    lowered = text.lower()
    if 'permission is hereby granted, free of charge' in lowered and 'the software is provided "as is"' in lowered: return 'MIT'
    if 'apache license' in lowered and 'version 2.0' in lowered: return 'Apache-2.0'
    if 'redistribution and use in source and binary forms' in lowered and 'neither the name' in lowered: return 'BSD-3-Clause'
    if 'redistribution and use in source and binary forms' in lowered and 'this software is provided' in lowered: return 'BSD-2-Clause'
    return None


def license_for(key):
    repo, commit = key
    digest = hashlib.sha256(f'{repo}@{commit}'.encode()).hexdigest()
    directory = ROOT / 'licenses'
    directory.mkdir(parents=True, exist_ok=True)
    metadata = directory / f'{digest}.json'
    if metadata.exists():
        cached = json.loads(metadata.read_text(encoding='utf-8'))
        if not cached['spdx_candidate']:
            return key, cached
        evidence_path = ROOT/cached['evidence_file']
        if evidence_path.exists() and hashlib.sha256(evidence_path.read_bytes()).hexdigest() == cached['sha256']:
            return key, cached
    for name in ['LICENSE', 'LICENSE.txt', 'LICENSE.md', 'COPYING', 'LICENSE.rst']:
        url = f'https://raw.githubusercontent.com/{repo}/{commit}/{name}'
        try:
            request = urllib.request.Request(url, headers={'User-Agent':'Forge-research/1.0'})
            with urllib.request.urlopen(request, timeout=15) as response:
                raw = response.read(300000)
            text = raw.decode('utf-8', errors='replace')
            license_id = license_kind(text)
            if license_id:
                (directory / f'{digest}.txt').write_bytes(raw)
                result = {'repo':repo, 'commit':commit, 'spdx_candidate':license_id, 'url':url,
                          'evidence_file':f'licenses/{digest}.txt', 'sha256':hashlib.sha256(raw).hexdigest(),
                          'scope':'repository license; file-specific overrides still require review'}
                metadata.write_text(json.dumps(result, indent=2), encoding='utf-8')
                return key, result
        except (urllib.error.URLError, TimeoutError, OSError): continue
    result = {'repo':repo, 'commit':commit, 'spdx_candidate':None, 'scope':'unverified; excluded from training export'}
    metadata.write_text(json.dumps(result, indent=2), encoding='utf-8')
    return key, result


def build(doc_limit, repair_limit):
    candidates, rejected = [], Counter()
    source_counts, repo_counts = Counter(), Counter()
    for source in ['swe-gym', 'codesearchnet-python']:
        directory = ROOT / 'raw' / source
        manifest = json.loads((directory / 'source.json').read_text(encoding='utf-8'))
        parquet = pq.ParquetFile(directory / 'train-00000-of-00001.parquet')
        source_counts[source] = parquet.metadata.num_rows
        if source == 'swe-gym':
            raw_rows = parquet.read().to_pylist()
            raw_rows.sort(key=lambda row: hashlib.sha256(row['instance_id'].encode()).hexdigest())
            iterator = iter(raw_rows)
        else:
            iterator = (row for batch in parquet.iter_batches(batch_size=512) for row in batch.to_pylist())
        selected = 0
        limit = repair_limit if source == 'swe-gym' else doc_limit
        for raw in iterator:
            if selected >= limit: break
            if source == 'swe-gym':
                repo, commit = raw['repo'], raw['base_commit']
                cleaned = clean_repair(raw['problem_statement'], raw['patch'])
                url = f'https://github.com/{repo}/commit/{commit}'
                provenance = {'instance_id':raw['instance_id'], 'context':'pre-fix diff excerpts; partial', 'execution_verified':False}
            else:
                repo, url = raw['repository_name'], raw['func_code_url']
                if repo_counts[repo] >= 40:
                    rejected['repository_cap'] += 1
                    continue
                match = re.match(r'https://github.com/([^/]+/[^/]+)/blob/([0-9a-f]{40})/', url)
                if not match or match.group(1).lower() != repo.lower():
                    rejected['missing_commit_provenance'] += 1
                    continue
                commit = match.group(2)
                cleaned = clean_documentation(raw['func_code_string'], raw['func_documentation_string'])
                provenance = {'file':raw['func_path_in_repository'], 'function':raw['func_name'], 'syntax_verified':True, 'execution_verified':False}
            if not cleaned:
                rejected['quality_length_syntax_or_sensitive_content'] += 1
                continue
            if not re.fullmatch(r'[\w.-]+/[\w.-]+', repo) or not re.fullmatch(r'[a-f0-9]{40}', commit):
                rejected['invalid_provenance'] += 1
                continue
            provenance.update({'dataset':manifest['dataset'], 'dataset_revision':manifest['revision'],
                               'original_split':'train', 'repo':repo.lower(), 'commit':commit,
                               'source_url':url, 'target_origin':'upstream repository artifact; not generated by Forge'})
            cleaned['provenance'] = provenance
            candidates.append(cleaned)
            selected += 1
            repo_counts[repo] += 1
        print(f'{source}: {selected} candidates from {source_counts[source]} downloaded rows', flush=True)
    keys = sorted({(row['provenance']['repo'],row['provenance']['commit']) for row in candidates})
    print(f'Checking repository license at {len(keys)} pinned revisions (cached on rerun)', flush=True)
    licenses = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for index, (key, evidence) in enumerate(pool.map(license_for, keys), 1):
            licenses[key] = evidence
            if index % 25 == 0: print(f'License checks: {index}/{len(keys)}', flush=True)
    rows, quarantine = [], []
    for row in candidates:
        provenance = row['provenance']
        evidence = licenses[(provenance['repo'], provenance['commit'])]
        if not evidence['spdx_candidate']:
            quarantine.append({'source_url':provenance['source_url'], 'reason':'license_unverified'})
            continue
        provenance['license'] = evidence
        rows.append(row)
    accepted, duplicates = corpus(rows)
    rejected['duplicate_normalized_input'] = duplicates
    rejected['license_unverified'] = len(quarantine)
    output = ROOT / 'prepared'
    output.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    for split in ['train', 'validation', 'test']:
        selected = [row for row in accepted if row['split'] == split]
        counts[split] = len(selected)
        (output / f'{split}.jsonl').write_text(''.join(json.dumps(row, ensure_ascii=False)+'\n' for row in selected), encoding='utf-8')
    (output / 'quarantine.json').write_text(json.dumps(quarantine, indent=2), encoding='utf-8')
    summary = {'downloaded_rows':dict(source_counts), 'candidate_count':len(candidates), 'accepted_count':len(accepted),
               'splits':dict(counts), 'tasks':dict(Counter(row['task'] for row in accepted)),
               'repositories':len({row['provenance']['repo'] for row in accepted}), 'rejections':dict(rejected),
               'split_policy':'sha256(lowercase repo) buckets 80/10/10, across both sources',
               'limitations':['Not runtime verified; do not execute untrusted code on host.',
                  'Automated permissive repo-license detection is not file-level legal review.',
                  'Exact whitespace-normalized deduplication only; near-clones and forks need further audit.',
                  'Repair context is partial. No claim of SWE-bench/TestGenEval decontamination.',
                  'Length gates are characters, not Qwen token counts; tokenize before training.',
                  'This pilot covers documentation and bug fixes, not all six agents.']}
    (output / 'manifest.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    archive = ROOT / 'forge-real-data-pilot.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as bundle:
        for name in ['train.jsonl', 'validation.jsonl', 'test.jsonl', 'manifest.json']:
            bundle.write(output/name, name)
        evidence_files = {row['provenance']['license']['evidence_file'] for row in accepted}
        for name in sorted(evidence_files): bundle.write(ROOT/name, name)
        for source in ['swe-gym', 'codesearchnet-python']:
            bundle.write(ROOT/'raw'/source/'source.json', f'sources/{source}.json')
            bundle.write(ROOT/'raw'/source/'README.source.md', f'sources/{source}.md')
    print(json.dumps(summary, indent=2), flush=True)
    print(f'Colab bundle: {archive} ({archive.stat().st_size:,} bytes)', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--documentation-limit', type=int, default=5000)
    parser.add_argument('--repair-limit', type=int, default=200)
    args = parser.parse_args()
    build(args.documentation_limit, args.repair_limit)
