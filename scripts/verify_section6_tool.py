"""One live agent-tool boundary probe; no model calls or test-suite execution."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
os.environ['FORGE_WORKSPACE_ROOT']=str(ROOT)
sys.path.insert(0,str(ROOT/'backend'))
from fastapi.testclient import TestClient
from app.main import app

response=TestClient(app).post('/api/tools/call',json={'name':'sandbox.run','approved':True,
    'payload':{'workspace_path':'docs/section6-20261017/isolation-project','command':['pytest','--version']}})
data=response.json()
result=data.get('result',{})
name=result.get('run_id','')
remaining=subprocess.run(['docker','ps','-a','--filter',f'name=^/{name}$','--format','{{.Names}}'],
    capture_output=True,text=True,timeout=10,check=True).stdout.splitlines() if name else []
report={'http_status':response.status_code,'response':data,'remaining_owned':remaining,
    'scope':'Live agent/UI tool dispatch into Docker, version command only; no model or test-suite run',
    'passed':response.status_code==200 and result.get('status')=='completed' and name.startswith('docker-') and not remaining}
(ROOT/'docs/section6-20261017/tool-boundary-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print('agent Docker boundary passed:',report['passed'])
raise SystemExit(0 if report['passed'] else 1)
