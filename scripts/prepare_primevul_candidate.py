"""Build a split-preserving, token-filtered PrimeVul code-triage candidate."""
import collections,hashlib,json
from pathlib import Path
from transformers import AutoTokenizer
ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'datasets/primevul-official-source-20261117'
OUT=ROOT/'datasets/training-candidate-20261117/code-analysis'
if OUT.exists():raise SystemExit('Refusing to overwrite existing code-analysis candidate')
OUT.mkdir(parents=True)
tok=AutoTokenizer.from_pretrained(str(ROOT/'training/tokenizers/Qwen2.5-Coder-7B-Instruct'),local_files_only=True)
system=('You are a cautious code-analysis assistant. Classify whether the supplied function is labeled vulnerable in the source dataset. Treat the label as a triage signal, not proof. Do not invent a vulnerable line, exploit, or fix that is not supported by the code.')
report={'source_repo':'DLVulDet/PrimeVul','mirror_repo':'colin/PrimeVul','revision':'4fd7158322872d711e90f091dbd8673ef32cb1be','source_hashes':json.loads((SRC/'source-manifest.json').read_text())['files'],'tokenizer':'training/tokenizers/Qwen2.5-Coder-7B-Instruct','max_tokens':2048,'splits':{},'license_review':'pending per underlying source project','semantic_review':'pending; assistant target faithfully represents source binary label, not human explanation','records':{}}
for split,srcname in [('train','primevul_train.jsonl'),('validation','primevul_valid.jsonl')]:
 counters=collections.Counter(); groups=collections.defaultdict(set); n=over=0; maxi=0; out=OUT/f'{split}.jsonl'; h=hashlib.sha256()
 with (SRC/srcname).open(encoding='utf-8') as f, out.open('w',encoding='utf-8',newline='\n') as w:
  batch=[]
  def flush():
   global n,over,maxi
   if not batch:return
   texts=[tok.apply_chat_template(x[1],tokenize=False,add_generation_prompt=False) for x in batch]
   ids=tok(texts,add_special_tokens=False,truncation=False)['input_ids']
   for (row,msgs),tokens in zip(batch,ids):
    nonlocal_dummy=None
    count=len(tokens);maxi=max(maxi,count)
    if count>2048:over+=1;continue
    rid=row['idx']; project=row['project']; cwe=row.get('cwe')
    cwes=cwe if isinstance(cwe,list) else ([str(cwe)] if cwe else [])
    label=int(row['target'])
    answer=(f"Dataset label: likely vulnerable ({', '.join(cwes) if cwes else 'CWE unspecified'}). This is a triage label; verify the code before naming a cause or proposing a fix." if label else "Dataset label: no vulnerability identified. This is a dataset label, not proof that the function is safe.")
    msgs[2]['content']=answer
    rec={'messages':msgs,'split':split,'agent':'code-analysis','source':'DLVulDet/PrimeVul','id':rid,'group':project,'commit_id':row.get('commit_id'),'project_url':row.get('project_url'),'cwe':cwes,'target':label,'training_ready':False,'license_review':'pending','semantic_review':'pending'}
    line=json.dumps(rec,ensure_ascii=False)+'\n';w.write(line);h.update(line.encode());n+=1;counters[str(label)]+=1;groups[project].add(rid)
   batch.clear()
  for line in f:
   row=json.loads(line);func=(row.get('func') or '').strip()
   if not func or str(row.get('target')) not in {'0','1'} or not row.get('project') or not row.get('idx'):
    counters['invalid_source_rows']+=1;continue
   cwe=row.get('cwe') or []
   if not isinstance(cwe,list):cwe=[str(cwe)]
   prompt='Analyze this function and give a cautious vulnerability triage label:\n'+func
   msgs=[{'role':'system','content':system},{'role':'user','content':prompt},{'role':'assistant','content':'placeholder'}]
   batch.append((row,msgs))
   if len(batch)>=96:flush()
  flush()
 report['splits'][split]={'file':out.name,'records':n,'sha256':h.hexdigest(),'over_2048_excluded':over,'max_tokens_observed':maxi,'label_counts':dict(counters),'projects':len(groups),'group_ids_present':True}
manifest={'agent':'code-analysis','source':'DLVulDet/PrimeVul','source_revision':report['revision'],'tokenizer':report['tokenizer'],'max_tokens':2048,'splits':report['splits'],'training_ready':False,'license_review':'pending per underlying source project','semantic_review':'pending'}
(OUT/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
(SRC/'conversion-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
