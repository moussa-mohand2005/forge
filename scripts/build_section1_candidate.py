"""Create a reversible, quarantined data candidate from current audited JSONL."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'datasets';OUT=ROOT/'datasets/training-candidate-20261117'
QUAR=ROOT/'datasets/quarantine-20261117'
if OUT.exists() or QUAR.exists(): raise SystemExit('Refusing to overwrite existing candidate/quarantine')
DUP=json.loads((ROOT/'docs/section1-audit-20261117/user-cross-split.json').read_text())
removed=next(iter(DUP.values()))[0]
# PrimeVul mirror is its original test dataset; preserve outside candidate pending replacement.
(QUAR/'code-analysis-primevul-original-test').mkdir(parents=True)
for p in (SOURCE/'code-analysis').iterdir():
 if p.name!='README.md':
  import shutil;shutil.copy2(p,QUAR/'code-analysis-primevul-original-test'/p.name)
summary={'candidate':'training-candidate-20261117','status':'blocked_not_training_ready','excluded_sources':['Code-TREAT/PrimeVul_original: publisher source is original PrimeVul test split; quarantined pending training-source replacement'],'removed_exact_user_duplicate':removed,'license_policy':'all records remain pending; candidate cannot train until source/license approval','excluded_code_analysis_records':sum(x['records'] for x in json.loads((QUAR/'code-analysis-primevul-original-test/manifest.json').read_text())['splits'].values()),'agents':{}}
for manifest in sorted(SOURCE.glob('*/manifest.json')):
 agent=manifest.parent.name
 if agent=='code-analysis':continue
 dest=OUT/agent;dest.mkdir(parents=True)
 old=json.loads(manifest.read_text());new=dict(old);new['status']='blocked_not_training_ready';new['source_manifest_sha256']=hashlib.sha256(manifest.read_bytes()).hexdigest();new['splits']={}
 for split,meta in old['splits'].items():
  src=manifest.parent/meta['file']; dst=dest/meta['file']; h=hashlib.sha256();count=0
  with src.open('rb') as r,dst.open('wb') as w:
   for no,line in enumerate(r,1):
    if agent=='devops' and removed['split']=='train' and split=='train' and no==removed['line']:continue
    w.write(line);h.update(line);count+=1
  new['splits'][split]={'file':meta['file'],'records':count,'sha256':h.hexdigest(),'parent_sha256':meta['sha256']}
 new['notes']=list(old.get('notes',[]))+['Reversible quarantine candidate. Not approved for training: source and license reviews remain pending.','Exact duplicate handling: lower-priority Train copy removed; Validation copy retained.']
 (dest/'manifest.json').write_text(json.dumps(new,indent=2,ensure_ascii=False),encoding='utf-8')
 summary['agents'][agent]=new['splits']
(OUT/'candidate-status.json').write_text(json.dumps({'status':'blocked_not_training_ready','reason':'five source/license reviews remain pending; Code Analysis source quarantined','required_before_training':['replace Code Analysis PrimeVul original-test source with a verified training source','resolve per-source/per-record license provenance','semantic review and fuzzy/external benchmark contamination checks','restore repository/group provenance or substantiate split separation','correct trainer sampling/mix implementation'],'automatic_training_approval':False},indent=2),encoding='utf-8')
(QUAR/'decisions.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
print(json.dumps(summary,indent=2))
