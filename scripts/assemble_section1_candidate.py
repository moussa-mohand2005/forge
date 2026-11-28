"""Assemble candidate from existing verified components; never alter source datasets."""
import hashlib,json,os
from pathlib import Path
root=Path('datasets/training-candidate-20261117');out=Path('datasets/training-candidate-assembled-20261118')
if out.exists():raise SystemExit('refuse overwrite')
out.mkdir();agents={}
for agent in ['code-review','debugging','devops','documentation','test-generation']:
 src=root/agent;dst=out/agent;dst.mkdir();m=json.loads((src/'manifest.json').read_text());splits={}
 for split,spec in m['splits'].items():
  os.link(src/spec['file'],dst/spec['file']);p=dst/spec['file'];h=hashlib.sha256(p.read_bytes()).hexdigest();assert h==spec['sha256'];splits[split]={'file':spec['file'],'records':spec['records'],'sha256':h}
 nm={**m,'splits':splits,'training_ready':False,'license_review':'pending'};(dst/'manifest.json').write_text(json.dumps(nm,indent=2),encoding='utf-8');agents[agent]=splits
src=root/'code-analysis-primevul-strict3';dst=out/'code-analysis';dst.mkdir();m=json.loads((src/'manifest.json').read_text());splits={}
for split,spec in m['splits'].items():
 os.link(src/spec['file'],dst/spec['file']);p=dst/spec['file'];h=hashlib.sha256(p.read_bytes()).hexdigest();assert h==spec['sha256'];splits[split]={'file':spec['file'],'records':spec['records'],'sha256':h}
nm={**m,'splits':splits,'training_ready':False,'license_review':'pending per underlying project'};(dst/'manifest.json').write_text(json.dumps(nm,indent=2),encoding='utf-8');agents['code-analysis']=splits
status={'name':'training-candidate-assembled-20261118','status':'blocked_not_training_ready','automatic_training_approval':False,'reasons':['Per-source/per-repository license review pending','Semantic quality review pending','External benchmark contamination and fuzzy clone audit pending','Code-review repository separation not verifiable from source-transformed outputs','Trainer does not yet implement the selected sampling fractions'], 'primevul_note':'Official PrimeVul source split; all training rows from projects overlapping validation removed. PrimeVul project-level licences not individually verified.','devops_note':'exact normalized user duplicate removed from Train; validation copy retained.','agents':agents}
(out/'candidate-status.json').write_text(json.dumps(status,indent=2),encoding='utf-8');print('assembled six-agent structural candidate; training remains blocked')
