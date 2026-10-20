"""Exercise generated-test HTTP API on actual generated code and real containers."""
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
os.environ['FORGE_WORKSPACE_ROOT']=str(ROOT)
sys.path.insert(0,str(ROOT/'backend'))
from fastapi.testclient import TestClient
from app.main import app


def main():
    out=ROOT/'docs/section6-20261017'; report={'runs':[]}
    cases=json.loads((ROOT/'evaluation/section6/cases.json').read_text())
    client=TestClient(app)
    for language in ('python','typescript'):
        case=next(c for c in cases if c['language']==language and c['kind']=='unit')
        generation=json.loads((out/case['id']/'generation.json').read_text())
        folder=out/'api-validation-project'/language; folder.mkdir(parents=True,exist_ok=True)
        (folder/case['file']).write_text(case['source'],encoding='utf-8')
        if language=='typescript':
            (folder/'package.json').write_text(json.dumps({'type':'module','scripts':{'test':'vitest'}}))
            (folder/'vitest.config.js').write_text("export default {cacheDir:'/tmp/api-vite',test:{maxWorkers:1,fileParallelism:false,globals:true,coverage:{reportsDirectory:'/tmp/api-coverage',reporter:['text']}}};")
            (folder/'unrelated.test.ts').write_text("import {it} from 'vitest';it('must not run',()=>{throw new Error('UNRELATED_TEST_EXECUTED')});")
        else: (folder/'test_unrelated.py').write_text("def test_must_not_run(): raise RuntimeError('UNRELATED_TEST_EXECUTED')\n")
        before=hashlib.sha256((folder/case['file']).read_bytes()).hexdigest()
        payload={'workspace_path':str(folder),'test_path':'test_candidate.py' if language=='python' else 'candidate.test.ts',
                 'test_code':generation['response']['test_code'],'runner':'pytest' if language=='python' else 'npm',
                 'approved':True,'coverage':True,'timeout_seconds':60}
        response=client.post('/api/tests/validate',json=payload)
        row={'language':language,'http_status':response.status_code,'response':response.json(),
             'trace_id':response.headers.get('X-Forge-Request-ID'),
             'source_unchanged':before==hashlib.sha256((folder/case['file']).read_bytes()).hexdigest(),
             'temporary_files_remaining':[p.name for p in folder.iterdir() if p.name.startswith(('test_forge_generated_','.forge-generated-'))]}
        report['runs'].append(row)
        print(language,response.status_code,row['response'].get('status'),flush=True)
    report['passed']=all(r['http_status']==200 and r['response'].get('status')=='completed'
        and r['response'].get('test_summary',{}).get('passed',0)>0
        and 'UNRELATED_TEST_EXECUTED' not in r['response'].get('stdout','')
        and r['source_unchanged'] and not r['temporary_files_remaining'] for r in report['runs'])
    (out/'api-validation-report.json').write_text(json.dumps(report,indent=2))
    return 0 if report['passed'] else 1


if __name__=='__main__': raise SystemExit(main())
