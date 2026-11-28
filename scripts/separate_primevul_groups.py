import json,hashlib
from pathlib import Path
src=Path('datasets/training-candidate-20261117/code-analysis-primevul-strict2');out=src.parent/'code-analysis-primevul-strict3'
if out.exists():raise SystemExit('refusing overwrite')
out.mkdir();val={json.loads(x)['group'] for x in (src/'validation.jsonl').open(encoding='utf-8')}
stats={}
for split in ['train','validation']:
 source=src/f'{split}.jsonl';dest=out/f'{split}.jsonl';h=hashlib.sha256();n=removed=0;projects=set()
 with source.open(encoding='utf-8') as r,dest.open('w',encoding='utf-8',newline='\n') as w:
  for line in r:
   row=json.loads(line)
   if split=='train' and row['group'] in val:removed+=1;continue
   w.write(line);h.update(line.encode());n+=1;projects.add(row['group'])
 stats[split]={'records':n,'sha256':h.hexdigest(),'projects':len(projects),'removed_overlapping_projects':removed if split=='train' else 0}
manifest=json.loads((src/'manifest.json').read_text());manifest['splits']={k:{**manifest['splits'][k],**stats[k]} for k in stats};manifest['training_ready']=False;manifest['group_separation']='Train projects intersect validation: zero (train rows from shared projects excluded)';(out/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
statusp=src.parent/'candidate-status.json';status=json.loads(statusp.read_text());status['code_analysis_candidate']='code-analysis-primevul-strict3/manifest.json';status['code_analysis_removed_for_group_overlap']=stats['train']['removed_overlapping_projects'];statusp.write_text(json.dumps(status,indent=2),encoding='utf-8')
print(json.dumps(stats,indent=2))
