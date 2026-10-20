"""Full split/task/language profile and tokenizer identity; not training approval."""
import argparse
import hashlib
import json
import math
import tempfile
from collections import Counter
from pathlib import Path

from training.repair_dataset_blockers import iter_archive
from training.verify_prepared_bundle import sha256_file
from training.eligibility import eligible_for_training

ALIASES={'py':'python','python':'python','js':'javascript','javascript':'javascript','ts':'typescript',
         'java':'java','go':'go','golang':'go','c++':'cpp','c#':'csharp','sh':'bash','shell':'bash'}


def profile_bundle(manifest_path,tokenizer_dir,output):
    manifest_path,tokenizer_dir,output=map(Path,(manifest_path,tokenizer_dir,output))
    if output.exists():raise FileExistsError(output)
    manifest_hash=sha256_file(manifest_path)
    manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
    config_bytes=(tokenizer_dir/'tokenizer_config.json').read_bytes()
    config=json.loads(config_bytes)
    template=config.get('chat_template')
    if not isinstance(template,str) or not template.strip():raise ValueError('Tokenizer chat template missing')
    tokenizer_files={p.name:(hashlib.sha256(config_bytes).hexdigest() if p.name=='tokenizer_config.json' else sha256_file(p))
                     for p in sorted(tokenizer_dir.iterdir()) if p.is_file()}
    datasets,archives={},{}
    for name,declared in manifest['datasets'].items():
        if any(c in name for c in ('/','\\',':')) or name in ('.','..'):raise ValueError('Unsafe dataset name')
        archive=manifest_path.parent/(name+'-training-ready.zip')
        if sha256_file(archive)!=manifest['build_stats'][name]['sha256']:raise ValueError('Archive SHA256 mismatch')
        archives[name]=archive
        splits={s:{'records':0,'eligible_flag_true':0,'not_approved':0,'languages':Counter(),'sources':Counter(),
                   'tokens':{'total':0,'minimum':None,'maximum':0,'mean':0.0}} for s in ('train','validation','test')}
        flags=Counter()
        for row in iter_archive(archive):
            item=splits[row['split']];item['records']+=1
            approved=eligible_for_training(row)
            item['eligible_flag_true' if approved else 'not_approved']+=1
            flags[str(row.get('semantic_review','unspecified'))]+=1
            meta=row.get('metadata') or {}
            language=meta.get('language') or meta.get('programming_language') or meta.get('lang') or 'unknown'
            language=str(language).strip().lower() or 'unknown'
            item['languages'][ALIASES.get(language,language)]+=1
            item['sources'][str(meta.get('source') or 'unknown')]+=1
            value=row.get('token_count')
            if type(value) is not int or not 0<=value<=2048:raise ValueError('Missing/out-of-budget token count')
            tokens=item['tokens'];tokens['total']+=value
            tokens['minimum']=value if tokens['minimum'] is None else min(tokens['minimum'],value)
            tokens['maximum']=max(tokens['maximum'],value)
        for split,item in splits.items():
            if item['records']!=declared['splits'][split]:raise ValueError('Declared split count mismatch')
            item['tokens']['mean']=round(item['tokens']['total']/item['records'],2) if item['records'] else 0.0
        if sum(x['records'] for x in splits.values())!=declared['records']:raise ValueError('Declared record count mismatch')
        datasets[name]={'splits':splits,'semantic_review_flags':dict(flags),'source_archive_sha256':manifest['build_stats'][name]['sha256']}
    eligible={n:d['splits']['train']['eligible_flag_true'] for n,d in datasets.items()}
    denominator=sum(math.sqrt(n) for n in eligible.values())
    report={'source_manifest_sha256':manifest_hash,'datasets':datasets,'training_approved':False,
            'tokenizer':{'files':tokenizer_files,'chat_template_sha256':hashlib.sha256(template.encode()).hexdigest(),
                         'add_generation_prompt':False,'max_sequence_length':2048,'truncation':False},
            'sampling_proposal':{'status':'not_finalized_pending_quality_and_overlap','split':'train',
                                 'eligible_train_records':eligible,'task_probabilities':{n:round(math.sqrt(c)/denominator,8) if denominator else 0.0 for n,c in eligible.items()},
                                 'formula':'p(task) proportional to sqrt(eligible train count); within-task sampling must be deterministic and training-only',
                                 'limits':'Readiness flags are necessary, not sufficient semantic approval; no Test/Validation weighting. Language balancing not finalized.'}}
    if sha256_file(manifest_path)!=manifest_hash:raise ValueError('Manifest changed')
    for name,path in archives.items():
        if sha256_file(path)!=manifest['build_stats'][name]['sha256']:raise ValueError('Source changed')
    for name,value in tokenizer_files.items():
        if sha256_file(tokenizer_dir/name)!=value:raise ValueError('Tokenizer changed')
    cards=['# Current bundle dataset cards','',f'Manifest SHA256: `{manifest_hash}`','',
           'Status: **not training approved**. Source readiness flags are not independently verified target correctness.',
           'Original archives and prior quarantine decisions are preserved. No new legal approval condition is imposed.',
           'License metadata inherited from the manifest is documented below, not legal clearance.','']
    for name,data in datasets.items():
        cards += ['## '+name,'',f"Archive SHA256: `{data['source_archive_sha256']}`",'',
                  'Source/license metadata: `'+json.dumps(manifest['datasets'][name].get('license',{}),ensure_ascii=False)+'`','',
                  'Per-split task/language/source/token/eligibility counts are in `profile.json`. Unknown source/language stays unknown.',
                  'Semantic review flags: `'+json.dumps(data['semantic_review_flags'])+'`','']
    cards += ['## Limits','',
              'This snapshot is not final sampling or a training recipe. Near-duplicates, forks, benchmark coverage, CVE semantics and real baseline remain separate prerequisites.',
              'Counts do not infer language from generated answers or promote pending records. No source examples are executed.']
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.profile-',dir=output.parent) as tmp:
        staging=Path(tmp)/'profile';staging.mkdir()
        (staging/'profile.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        (staging/'dataset-cards.md').write_text('\n'.join(cards)+'\n',encoding='utf-8')
        if output.exists():raise FileExistsError(output)
        staging.rename(output)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path);parser.add_argument('tokenizer',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args();result=profile_bundle(args.manifest,args.tokenizer,args.output)
    print(json.dumps({'profiled_records':sum(d['splits'][s]['records'] for d in result['datasets'].values() for s in d['splits']),
                      'training_approved':False,'source_manifest_sha256':result['source_manifest_sha256']}))
