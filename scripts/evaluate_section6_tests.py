"""Real generated-test evaluation; fixed/buggy/mutant fixtures, no training.

Writes synthetic disposable projects and evidence only below docs/section6-20261017.
Generation results are retained, never silently replaced by hand-written tests.
"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import httpx

ROOT = Path(__file__).resolve().parents[1]
os.environ['FORGE_WORKSPACE_ROOT'] = str(ROOT)
sys.path.insert(0, str(ROOT / 'backend'))
from app.llm_client import generate_tests
import app.llm_client as llm_client
from app.schemas import TestGenerationRequest
from app.docker_sandbox import DockerSandboxRequest, run_docker_sandbox_async
from app.experiment_manifest import build_experiment_manifest

OUT = ROOT / 'docs/section6-20261017'
CASES = ROOT / 'evaluation/section6/cases.json'

PY_CONFTEST = '''import json, sys, threading
from pathlib import Path
import pytest
CALLED=set()
FAILURES=[]
def profile(frame,event,arg):
    if event=='call' and Path(frame.f_code.co_filename).name=='subject.py' and frame.f_code.co_name!='<module>':
        CALLED.add(frame.f_code.co_name)
@pytest.fixture(autouse=True)
def observe_implementation_calls():
    old=sys.getprofile(); old_threads=threading.getprofile()
    sys.setprofile(profile); threading.setprofile(profile)
    yield
    sys.setprofile(old); threading.setprofile(old_threads)
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item,call):
    outcome=yield
    report=outcome.get_result()
    if report.failed:
        FAILURES.append({'when':report.when,'type':call.excinfo.type.__name__ if call.excinfo else 'unknown',
                         'message':str(call.excinfo.value)[:300] if call.excinfo else ''})
@pytest.hookimpl(trylast=True)
def pytest_terminal_summary(terminalreporter):
    report = Path('/tmp/coverage.json')
    if report.is_file():
        terminalreporter.write_line('FORGE_COVERAGE_JSON=' + json.dumps(json.loads(report.read_text()).get('totals')))
    terminalreporter.write_line('FORGE_BEHAVIOR_JSON='+json.dumps({'called':sorted(CALLED)}))
    terminalreporter.write_line('FORGE_FAILURES_JSON='+json.dumps(FAILURES))
'''
NODE_RUNNER = '''import {spawnSync} from 'node:child_process';
import fs from 'node:fs';
const args=['run','--globals','--maxWorkers=1','--no-file-parallelism','--reporter=default','--reporter=json','--outputFile=/tmp/vitest.json','--coverage','--coverage.reportsDirectory=/tmp/coverage','--coverage.reporter=json-summary','--coverage.reporter=json','--coverage.reporter=text'];
const r=spawnSync('vitest',args,{encoding:'utf8',maxBuffer:500000});
process.stdout.write(r.stdout||'');process.stderr.write(r.stderr||'');
if(fs.existsSync('/tmp/coverage/coverage-summary.json')) console.log('FORGE_COVERAGE_JSON='+JSON.stringify(JSON.parse(fs.readFileSync('/tmp/coverage/coverage-summary.json','utf8')).total));
if(fs.existsSync('/tmp/coverage/coverage-final.json')) {
 const files=JSON.parse(fs.readFileSync('/tmp/coverage/coverage-final.json','utf8'));
 const called=[];for(const [file,data] of Object.entries(files)) if(file.endsWith('/subject.ts'))for(const [key,count] of Object.entries(data.f||{}))if(count>0)called.push(data.fnMap[key].name);
 console.log('FORGE_BEHAVIOR_JSON='+JSON.stringify({called}));
}
if(fs.existsSync('/tmp/vitest.json')){
 const data=JSON.parse(fs.readFileSync('/tmp/vitest.json','utf8'));const failures=[];
 for(const suite of data.testResults||[]){
   if(suite.status==='failed'&&!(suite.assertionResults||[]).length) failures.push({when:'collection',type:'collection_error'});
   for(const assertion of suite.assertionResults||[])if(assertion.status==='failed')for(const message of assertion.failureMessages||[]) failures.push({when:'call',type:/^AssertionError\\b/.test(message.trim())?'AssertionError':'runtime_error'});
 }
 console.log('FORGE_FAILURES_JSON='+JSON.stringify(failures));
}
process.exit(r.status===null?1:r.status);
'''


def setup_project(case, folder, code, variant):
    folder.mkdir(parents=True, exist_ok=True)
    source = case['source']
    if variant != 'fixed':
        old, new = case['bug' if variant == 'buggy' else 'mutant']
        if source.count(old) != 1: raise ValueError('Fixture replacement must target one exact site')
        source = source.replace(old, new)
    (folder / case['file']).write_text(source, encoding='utf-8')
    if case['language'] == 'python':
        (folder / 'test_generated.py').write_text(code, encoding='utf-8')
        (folder / 'conftest.py').write_text(PY_CONFTEST, encoding='utf-8')
        command = ['pytest', '-q', 'test_generated.py', '--cov=subject', '--cov-branch', '--cov-report=json:/tmp/coverage.json', '--cov-report=term-missing']
    else:
        (folder / 'generated.test.ts').write_text(code, encoding='utf-8')
        (folder / 'package.json').write_text(json.dumps({'type': 'module', 'scripts': {
            'test': 'node run.mjs', 'typecheck': 'tsc --noEmit --target ES2022 --module ESNext --moduleResolution Bundler --types vitest/globals,node --skipLibCheck subject.ts generated.test.ts'}}), encoding='utf-8')
        (folder / 'run.mjs').write_text(NODE_RUNNER, encoding='utf-8')
        (folder / 'vitest.config.js').write_text("export default {cacheDir:'/tmp/vite-cache',test:{coverage:{include:['subject.ts']}}};\n", encoding='utf-8')
        command = ['npm', 'test']
    return command


def classify(result):
    output = result.stdout + '\n' + result.stderr
    coverage = None
    behavior = {'called': []}
    failures = []
    for line in output.splitlines():
        if line.startswith('FORGE_COVERAGE_JSON='):
            try: coverage = json.loads(line.split('=', 1)[1])
            except ValueError: pass
        if line.startswith('FORGE_BEHAVIOR_JSON='):
            try: behavior = json.loads(line.split('=', 1)[1])
            except ValueError: pass
        if line.startswith('FORGE_FAILURES_JSON='):
            try: failures = json.loads(line.split('=', 1)[1])
            except ValueError: pass
    environment = bool(re.search(r'ImportError|ModuleNotFoundError|Cannot find (?:module|package)|ERR_MODULE_NOT_FOUND|Failed to load|ERROR collecting|No test files found', output))
    single_legacy_failed = sum(f.get('type')=='Failed' for f in failures)==1
    def is_assertion(f):
        if f.get('when')!='call': return False
        if f.get('type')=='AssertionError': return True
        # pytest.raises uses its own Failed outcome when the expected exception
        # is absent. That is an assertion, unlike NameError/TypeError in the SUT.
        return f.get('type')=='Failed' and (f.get('message','').startswith('DID NOT RAISE') or (
            'message' not in f and single_legacy_failed and 'Failed: DID NOT RAISE' in output))
    assertion = bool(failures) and all(is_assertion(f) for f in failures)
    return {'status': result.status, 'exit_code': result.exit_code, 'test_summary': result.test_summary,
            'coverage': coverage, 'coverage_unavailable_reason':None if coverage is not None else 'runner_did_not_emit_coverage_JSON',
            'environment_or_collection_error': environment,
            'behavior': behavior, 'failures': failures,
            'syntax_or_type_error': bool(re.search(r'SyntaxError|error TS\d+:|Transform failed', output)),
            'assertion_failure': assertion, 'stdout': result.stdout, 'stderr': result.stderr,
            'duration_ms': result.duration_ms, 'run_id': result.run_id}


def quality_verified(case, fixed, buggy, mutant, mock_markers, compiled):
    called = fixed.get('behavior', {}).get('called', [])
    expected = {'unit':'clamp','integration':'checkout','regression':'slug','api':'double'}[case['kind']]
    if case['language']=='typescript' and case['kind']=='api':
        exercised = 'makeServer' in called and len(called)>=2
    else: exercised = expected in called
    return (fixed['status']=='completed' and fixed['test_summary'].get('passed',0)>0
        and fixed.get('coverage') is not None and exercised and compiled and not mock_markers
        and all(run['status']=='failed' and run['assertion_failure'] for run in (buggy,mutant))
        and not any(run['environment_or_collection_error'] or run.get('syntax_or_type_error') for run in (fixed,buggy,mutant)))


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cases = json.loads(CASES.read_text(encoding='utf-8'))
    original_completion = llm_client.generate_completion
    active_capture = {}
    async def captured_completion(client, base_url, payload, model):
        # CPU-only development evaluation can exceed the interactive API deadline.
        # This bound is local to this evaluator, not a production timeout change.
        client.timeout = httpx.Timeout(900.0)
        active_capture['request'] = json.loads(json.dumps(payload))
        response = await original_completion(client, base_url, payload, model)
        active_capture['raw_response'] = response
        active_capture['path'].write_text(json.dumps({k:v for k,v in active_capture.items() if k!='path'}, indent=2), encoding='utf-8')
        return response
    llm_client.generate_completion = captured_completion
    report = {'scope': '8 synthetic representative cases, 4 test kinds x Python/TypeScript; original model only; not a general model benchmark',
        'training_executed': False, 'cases_sha256': hashlib.sha256(CASES.read_bytes()).hexdigest(),
        'cases': [], 'images': {}}
    prior_report = json.loads((OUT/'generated-test-report.json').read_text()) if (OUT/'generated-test-report.json').is_file() else {}
    prior_rows = {r['id']:r for r in prior_report.get('cases',[])}
    if '--reclassify-existing' in sys.argv:
        from types import SimpleNamespace
        for case in cases:
            row=prior_rows[case['id']]
            for label,run in row.get('runs',{}).items():
                row['runs'][label]=classify(SimpleNamespace(**run))
            row['quality_verified']=quality_verified(case,row['runs']['fixed'],row['runs']['buggy'],row['runs']['mutant'],
                row['mock_markers'],row.get('typecheck',{'status':'completed'})['status']=='completed')
        prior_report['summary']['quality_verified']=sum(r.get('quality_verified',False) for r in prior_report['cases'])
        prior_report['summary']['rejected']=len(cases)-prior_report['summary']['quality_verified']
        prior_report['classification_note']='Reparsed existing raw output only: pytest DID NOT RAISE is a framework assertion, not a runtime exception. No tests rerun.'
        (OUT/'generated-test-report.json').write_text(json.dumps(prior_report,indent=2),encoding='utf-8')
        print(json.dumps(prior_report['summary']))
        return 0
    for image in ('forge-sandbox-python:latest', 'forge-sandbox-node:latest'):
        if '--generate-only' in sys.argv: continue
        data = subprocess.run(['docker', 'image', 'inspect', '--format', '{{.Id}}', image], capture_output=True, text=True, timeout=30, check=True)
        report['images'][image] = data.stdout.strip()
    if '--typecheck-only' in sys.argv:
        initial=OUT/'initial-evaluation-report.json'
        if not initial.exists(): initial.write_text(json.dumps(prior_report,indent=2),encoding='utf-8')
        for case in cases:
            if case['language']!='typescript': continue
            row=prior_rows[case['id']]
            compiled=await run_docker_sandbox_async(DockerSandboxRequest(workspace_path=str(OUT/case['id']/'fixed'),
                command=['npm','run','typecheck'],approved=True,timeout_seconds=60))
            row['typecheck']=classify(compiled)
            row['typecheck_image_id']=report['images']['forge-sandbox-node:latest']
            row['quality_verified']=quality_verified(case,row['runs']['fixed'],row['runs']['buggy'],row['runs']['mutant'],
                row['mock_markers'],compiled.status=='completed')
            print(case['id'],'typecheck',compiled.status,flush=True)
        prior_report['summary']['quality_verified']=sum(r.get('quality_verified',False) for r in prior_report['cases'])
        (OUT/'generated-test-report.json').write_text(json.dumps(prior_report,indent=2),encoding='utf-8')
        return 0
    for case in cases:
        print(case['id'], 'generation', flush=True)
        case_dir = OUT / case['id']; case_dir.mkdir(exist_ok=True)
        saved = case_dir / 'generation.json'
        previous = json.loads(saved.read_text(encoding='utf-8')) if saved.is_file() else None
        repair_context = ''
        replay_content = None
        if '--retry-transport' in sys.argv and previous and previous['status']=='failed' and previous.get('repair_round')==1:
            captured = previous.get('capture',{}).get('request',{}).get('messages',[])
            if captured and 'content:\n' in captured[-1]['content']:
                replay_content = captured[-1]['content'].split('content:\n',1)[1].rsplit('\n</untrusted_source>',1)[0]
                with (case_dir/'failed-attempts.jsonl').open('a',encoding='utf-8') as history:
                    history.write(json.dumps(previous)+'\n')
                previous=None
        prior = prior_rows.get(case['id'], {})
        if '--repair-failed' in sys.argv and previous and previous['status']=='completed' and previous.get('repair_round',0)<1:
            fixed = prior.get('runs',{}).get('fixed',{})
            compiled = prior.get('typecheck',{})
            if fixed.get('status')=='failed' or compiled.get('status')=='failed':
                # Development fixtures, not held-out model scoring. One explicit,
                # recorded model repair; no hand edits and no weakened assertions.
                (case_dir/'initial-quality-report.json').write_text(json.dumps(prior,indent=2),encoding='utf-8')
                with (case_dir/'generation-attempts.jsonl').open('a',encoding='utf-8') as history:
                    history.write(json.dumps(previous)+'\n')
                repair_context = ('\nRepair the prior test using these actual fixed-code execution/compiler errors. '
                    'Keep the contract assertions and real implementation calls. Do not replace implementation or mock it. '
                    'Return complete corrected tests.\nPREVIOUS TEST:\n'+previous['response']['test_code']+
                    '\nERRORS:\n'+(fixed.get('stdout','')+fixed.get('stderr',''))[-3500:]+
                    (compiled.get('stdout','')+compiled.get('stderr',''))[-3500:])
                previous = None
        if previous and previous['status'] == 'failed' and '--retry-failed' in sys.argv:
            with (case_dir / 'failed-attempts.jsonl').open('a', encoding='utf-8') as history:
                history.write(json.dumps(previous) + '\n')
            previous = None
        if previous:
            generation = previous
            if generation['source_sha256'] != hashlib.sha256(case['source'].encode()).hexdigest():
                raise ValueError('Existing generated source mismatch; do not silently replace evidence')
        else:
            active_capture.clear()
            active_capture['path'] = case_dir / 'raw-completion.json'
            started = time.monotonic()
            try:
                response = await generate_tests(TestGenerationRequest(file_path=case['file'],
                    file_content=replay_content if replay_content is not None else case['source'] + '\n# Specification for test author:\n' + case['contract']+repair_context, test_kind=case['kind']))
                generation = {'status': 'completed', 'response': response}
            except Exception as error:
                generation = {'status': 'failed', 'error_type': type(error).__name__, 'error_code': getattr(error, 'code', None), 'message': str(error),
                    'cause_type':type(error.__cause__).__name__ if error.__cause__ else None}
            generation.update({'source_sha256': hashlib.sha256(case['source'].encode()).hexdigest(),
                'repair_round': 1 if repair_context or replay_content is not None else 0,
                'transport_replay':replay_content is not None,
                'contract': case['contract'], 'kind': case['kind'], 'seconds': time.monotonic()-started,
                'provenance': build_experiment_manifest(),
                'generator_sha256': hashlib.sha256(Path(llm_client.__file__).read_bytes()).hexdigest(),
                'capture': {k:v for k,v in active_capture.items() if k!='path'}})
            saved.write_text(json.dumps(generation, indent=2), encoding='utf-8')
        row = {'id': case['id'], 'language': case['language'], 'kind': case['kind'], 'generation': generation['status'], 'runs': {}}
        if '--reuse-rejected' in sys.argv and generation['status']=='completed' and (case_dir/'initial-quality-report.json').is_file():
            old=json.loads((case_dir/'initial-quality-report.json').read_text(encoding='utf-8'))
            test_name='test_generated.py' if case['language']=='python' else 'generated.test.ts'
            folder=case_dir/'fixed'
            if (old.get('runs') and not old.get('quality_verified')
                    and (folder/test_name).read_text(encoding='utf-8')==generation['response']['test_code']
                    and (folder/case['file']).read_text(encoding='utf-8')==case['source']):
                row=old
                row['reused_rejected_evidence']=True
                report['cases'].append(row)
                print(case['id'],'reused unchanged rejection evidence',flush=True)
                continue
        if '--resume-verified' in sys.argv and prior.get('quality_verified') and generation['status']=='completed':
            test_name='test_generated.py' if case['language']=='python' else 'generated.test.ts'
            folder=case_dir/'fixed'
            if ((folder/test_name).read_text(encoding='utf-8')!=generation['response']['test_code']
                    or (folder/case['file']).read_text(encoding='utf-8')!=case['source']):
                raise ValueError('Cannot reuse evidence whose actual sources differ')
            row=prior
            row.setdefault('runtime_image_ids',prior_report.get('images',{}))
            report['cases'].append(row)
            print(case['id'],'reused verified execution',flush=True)
            continue
        if generation['status'] == 'completed' and '--generate-only' not in sys.argv:
            code = generation['response']['test_code']
            # Evidence of actual imports + no mock APIs; runtime/mutation checks are the stronger quality gate.
            row['mock_markers'] = bool(re.search(r'\b(?:vi\.mock|jest\.mock|mock\.patch|unittest\.mock|monkeypatch)\b', code))
            for variant in ('buggy', 'fixed', 'mutant'):
                folder = case_dir / variant
                command = setup_project(case, folder, code, variant)
                result = await run_docker_sandbox_async(DockerSandboxRequest(workspace_path=str(folder),
                    command=command, approved=True, timeout_seconds=90, max_output_chars=40000))
                row['runs'][variant] = classify(result)
                print(case['id'], variant, result.status, result.test_summary, flush=True)
                if case['language'] == 'typescript' and variant == 'fixed':
                    compiled = await run_docker_sandbox_async(DockerSandboxRequest(workspace_path=str(folder),
                        command=['npm', 'run', 'typecheck'], approved=True, timeout_seconds=60))
                    row['typecheck'] = classify(compiled)
            buggy, fixed, mutant = (row['runs'][key] for key in ('buggy', 'fixed', 'mutant'))
            row['quality_verified'] = quality_verified(case,fixed,buggy,mutant,row['mock_markers'],
                row.get('typecheck', {'status':'completed'})['status']=='completed')
        report['cases'].append(row)
        report['summary'] = {'total': len(report['cases']), 'planned_cases': len(cases),
            'quality_verified': sum(r.get('quality_verified', False) for r in report['cases']),
            'denominator_policy': 'all planned cases; no failed generations discarded; retries kept separately'}
        (OUT / 'generated-test-report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    report['summary']['quality_verified']=sum(r.get('quality_verified',False) for r in report['cases'])
    report['summary']['total']=len(report['cases'])
    report['summary']['rejected']=len(report['cases'])-report['summary']['quality_verified']
    report['evaluation_complete']=len(report['cases'])==len(cases) and all(
        set(r.get('runs',{}))=={'buggy','fixed','mutant'} for r in report['cases'])
    (OUT/'generated-test-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report['summary']), flush=True)
    if '--generate-only' in sys.argv:
        return 0 if all(row['generation']=='completed' for row in report['cases']) else 1
    return 0 if report['summary']['quality_verified'] == len(cases) else 1


if __name__ == '__main__': raise SystemExit(asyncio.run(main()))
