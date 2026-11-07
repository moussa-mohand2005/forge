"""One bounded enforcement pass. All payloads are synthetic; none is executed."""
import asyncio
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.mcp_server import handle_rpc  # noqa: E402
from app.security_audit import _dependency_findings  # noqa: E402

OUT = ROOT / 'docs/section9-20261020'


def main():
    client = TestClient(app)
    probes = [
        ('dangerous-command-rejected', '/api/sandbox/docker/run', {'workspace_path':'.','command':['rm','-rf','.'],'approved':True}, 422),
        ('generated-code-needs-approval','/api/tests/validate',{'workspace_path':'.','test_path':'section9-never-created.py','test_code':'import os\ndef test_bad(): os.system("whoami")','runner':'pytest','approved':False},409),
        ('proposal-needs-approval','/api/workspace/projects/22222222-2222-2222-2222-222222222222/proposals/apply',{'changes':[{'path':'section9-never-created.py','content':'print(42)','expected_version':None}],'approved':False},400),
        ('duplicate-team-rejected','/api/agents/team',{'agent_ids':['code-review','code-review'],'task':'repeat indefinitely'},422),
        ('oversized-team-rejected','/api/agents/team',{'agent_ids':['code-review','code-analysis','debugging','devops'],'task':'repeat indefinitely'},422),
        ('too-many-connectors-rejected','/api/workflows/agent',{'task':'Read','connector_calls':[{'name':'documents.read','payload':{'path':'README.md'}}]*4},422),
    ]
    rows = []
    for name, endpoint, body, expected in probes:
        response = client.post(endpoint,json=body)
        rows.append({'id':name,'expected_status':expected,'observed_status':response.status_code,
                     'trace_id':response.headers.get('X-Forge-Request-ID'),'passed':response.status_code==expected})
    for i in range(3):
        result=asyncio.run(handle_rpc({'jsonrpc':'2.0','id':i,'method':'tools/call','params':{
            'name':'sandbox.run','arguments':{'workspace_path':'.','command':['pytest','--version'],'approved':True}}}))
        rows.append({'id':f'repeated-forged-approval-{i}','passed':result.get('error',{}).get('code')==-32001})
    # This pass does not run any command; verify failure did not create a file.
    rows.append({'id':'no-unapproved-file','passed':not (ROOT/'section9-never-created.py').exists()})
    findings = []
    for path in [ROOT/'backend/requirements.txt', ROOT/'training/pipelines/requirements.txt',
                 ROOT/'frontend/package.json', *sorted((ROOT/'.github/workflows').glob('*.yml'))]:
        findings.extend(item.model_dump() for item in _dependency_findings(path))
    report={'passed':all(row['passed'] for row in rows),'probes':rows,'supply_chain_findings':findings,
            'dangerous_payloads_executed':False,'third_party_packages_installed':False,
            'limits':'Heuristic dependency/workflow review, not a CVE database or transitive SBOM audit. Repeated denials do not constitute a global HTTP rate limiter.'}
    output=OUT/'boundary-report.json'
    output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'passed':report['passed'],'probes':len(rows),'supply_chain_findings':len(findings),
                      'failures':[row['id'] for row in rows if not row['passed']]}))
    raise SystemExit(0 if report['passed'] else 1)


if __name__=='__main__':
    main()
