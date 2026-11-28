import collections,hashlib,json
from pathlib import Path
from transformers import AutoTokenizer
root=Path('datasets/training-candidate-20261117/code-analysis')
out=root.parent/'code-analysis-primevul-strict2'
if out.exists():raise SystemExit('output exists; refusing overwrite')
out.mkdir()
tok=AutoTokenizer.from_pretrained('training/tokenizers/Qwen2.5-Coder-7B-Instruct',local_files_only=True)
man={'agent':'code-analysis','source':'DLVulDet/PrimeVul','source_revision':'4fd7158322872d711e90f091dbd8673ef32cb1be','tokenizer_sha256':hashlib.sha256(Path('training/tokenizers/Qwen2.5-Coder-7B-Instruct/tokenizer.json').read_bytes()).hexdigest(),'max_tokens':2048,'training_ready':False,'license_review':'pending per underlying source project','semantic_review':'pending; source binary label expressed as triage label','splits':{}}
for split in ['train','validation']:
 st={'hash':hashlib.sha256(),'n':0,'over':0,'max':0,'labels':collections.Counter(),'projects':set()};dest=out/f'{split}.jsonl';batch=[]
 with (root/f'{split}.jsonl').open(encoding='utf-8') as src,dest.open('w',encoding='utf-8',newline='\n') as dst:
  def flush():
   if not batch:return
   ids=tok.apply_chat_template([r['messages'] for r in batch],tokenize=True,add_generation_prompt=False)
   for rec,seq in zip(batch,ids):
    if len(seq)>2048:st['over']+=1;continue
    line=json.dumps(rec,ensure_ascii=False)+'\n';dst.write(line);st['hash'].update(line.encode());st['n']+=1;st['labels'][str(rec['target'])]+=1;st['projects'].add(rec['group']);st['max']=max(st['max'],len(seq))
   batch.clear()
  for line in src:
   batch.append(json.loads(line))
   if len(batch)>=128:flush()
  flush()
 man['splits'][split]={'file':dest.name,'records':st['n'],'sha256':st['hash'].hexdigest(),'excluded_over_2048_after_final_template':st['over'],'max_tokens':st['max'],'label_counts':dict(st['labels']),'projects':len(st['projects'])}
(out/'manifest.json').write_text(json.dumps(man,indent=2),encoding='utf-8')
status_path=root.parent/'candidate-status.json';status=json.loads(status_path.read_text());status['code_analysis_candidate']='code-analysis-primevul-strict2/manifest.json';status['code_analysis_excluded_over_budget']=sum(x['excluded_over_2048_after_final_template'] for x in man['splits'].values());status_path.write_text(json.dumps(status,indent=2),encoding='utf-8')
print(json.dumps(man,indent=2))
