"""Link existing completed Kaggle training GPU peaks to immutable ZIP evidence."""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]

def main():
    archive=ROOT/'forge-debugging-final.zip'
    digest=hashlib.sha256()
    with archive.open('rb') as source:
        for block in iter(lambda:source.read(4*1024*1024),b''):digest.update(block)
    with zipfile.ZipFile(archive) as source:
        members={name:source.read(name) for name in ('configuration.json','training-result.json','gpu-memory-rank-0.json','gpu-memory-rank-1.json')}
    cfg=json.loads(members['configuration.json']);result=json.loads(members['training-result.json'])
    binding=hashlib.sha256(json.dumps(cfg['experiment'],sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    if result['status']!='completed' or not result['training_executed'] or binding!=result['binding']:
        raise RuntimeError('Existing evidence does not establish a completed, consistently bound run')
    report={'source_archive':archive.name,'archive_sha256':digest.hexdigest(),
        'member_sha256':{name:hashlib.sha256(data).hexdigest() for name,data in members.items()},
        'scope':'Existing user-provided completed Kaggle training, imported read-only. No new Qwen training started.',
        'experiment_binding':binding,'binding_matches':True,'status':'completed','global_step':result['global_step'],
        'training_seconds':result['metrics']['train_runtime'],
        'gpu_peak_scope':'Torch peaks since reset immediately before train through best-adapter save and reporting; includes allocator reservation, not just live tensors.',
        'gpu_peaks':{str(rank):json.loads(members[f'gpu-memory-rank-{rank}.json']) for rank in (0,1)},
        'model':{key:cfg['experiment'].get(key) for key in ('model_id','model_revision')},
        'hardware':{'gpu_names':cfg['experiment']['gpu_names'],'world_size':cfg['experiment']['world_size']},
        'versions':{key:cfg['experiment'].get(key) for key in ('python','packages','source_hashes','tokenizer_hashes','encoded_hashes','code_hashes','max_tokens','seed')},
        'cpu_ram_during_this_historical_run':{'available':False,'reason':'not recorded in archive; cannot reconstruct retroactively'},
        'energy':{'available':False,'reason':'not recorded in archive; do not infer energy from T4 TDP or runtime'},
        'limits':'Archive hashes establish linkage/integrity of supplied files, not independent attestation of the original machine.'}
    output=ROOT/'docs/section10-existing-kaggle-training-2026-10-16.json'
    output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({key:report[key] for key in ('archive_sha256','binding_matches','global_step','training_seconds','gpu_peaks')},indent=2))

if __name__=='__main__':main()
