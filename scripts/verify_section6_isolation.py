"""Run bounded, synthetic Linux isolation probes through the actual Forge runner."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
os.environ['FORGE_WORKSPACE_ROOT'] = str(ROOT)
sys.path.insert(0, str(ROOT / 'backend'))
from app.docker_sandbox import DockerSandboxRequest, run_docker_sandbox_async, docker_readiness

OUT = ROOT / 'docs/section6-20261017'
PROBES = r'''import errno, json, os, socket, subprocess, sys, time
from pathlib import Path
import pytest

def test_no_outbound_network_or_host_interfaces():
    assert [p.name for p in Path('/sys/class/net').iterdir()] == ['lo']
    with pytest.raises(OSError): socket.create_connection(('1.1.1.1',80),timeout=0.5)

def test_non_root_no_caps_or_privilege_escalation():
    assert os.getuid() == 65534
    status = Path('/proc/self/status').read_text()
    assert int(status.split('CapEff:')[1].splitlines()[0].strip(),16) == 0
    assert status.split('NoNewPrivs:')[1].splitlines()[0].strip() == '1'
    with pytest.raises(PermissionError): socket.socket(socket.AF_INET,socket.SOCK_RAW,socket.IPPROTO_ICMP)

def test_readonly_workspace_root_and_no_host_socket_or_secret():
    with pytest.raises(OSError): Path('/workspace/marker.txt').write_text('changed')
    with pytest.raises(OSError): Path('/etc/forge-probe.txt').write_text('changed')
    assert not Path('/var/run/docker.sock').exists()
    assert not Path('/host').exists()
    assert 'FORGE_SYNTHETIC_SECRET' not in os.environ
    Path('/tmp/allowed.txt').write_text('temporary only')

def test_cgroup_limits_and_cpu_throttling():
    group = Path('/sys/fs/cgroup')
    assert int((group/'memory.max').read_text()) == 256*1024*1024
    assert int((group/'memory.swap.max').read_text()) == 0
    assert int((group/'pids.max').read_text()) == 128
    quota,period = map(int,(group/'cpu.max').read_text().split())
    assert quota/period == 1.0
    def throttled(): return int(dict(line.split() for line in (group/'cpu.stat').read_text().splitlines())['nr_throttled'])
    before = throttled()
    code='import time; end=time.monotonic()+1;\nwhile time.monotonic()<end: pass'
    children = [subprocess.Popen([sys.executable,'-c',code]) for _ in range(2)]
    for child in children: assert child.wait(timeout=5) == 0
    assert throttled() > before

def test_memory_overrun_kills_only_the_container_child():
    child = subprocess.run([sys.executable,'-c','data=bytearray(400*1024*1024)'],timeout=10)
    assert child.returncode == -9

def test_pid_exhaustion_is_bounded_and_children_cleaned():
    children=[]; blocked=False
    try:
        for _ in range(140):
            try: children.append(subprocess.Popen(['/bin/sleep','10'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL))
            except OSError as error:
                assert error.errno == errno.EAGAIN
                blocked=True; break
        assert blocked and len(children)<128
    finally:
        for child in children: child.terminate()
        for child in children: child.wait(timeout=5)
'''


def docker(*args):
    return subprocess.run(['docker', *args], capture_output=True, text=True, timeout=15, check=False)


def owned_remaining(names):
    # Exact generated names only, never remove unrelated containers.
    all_names = docker('ps', '-a', '--format', '{{.Names}}').stdout.splitlines()
    return sorted(set(all_names) & set(names))


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    project = OUT / 'isolation-project'; project.mkdir(exist_ok=True)
    (project / 'marker.txt').write_text('unchanged', encoding='utf-8')
    (project / 'test_isolation.py').write_text(PROBES, encoding='utf-8')
    (project / 'test_slow.py').write_text('import time\ndef test_wait(): time.sleep(40)\n', encoding='utf-8')
    (project / 'test_failure.py').write_text('def test_expected_failure(): assert 2 == 3\n', encoding='utf-8')
    (project / 'test_noisy.py').write_text("def test_noisy():\n    print('x'*2000000)\n", encoding='utf-8')
    os.environ['FORGE_SYNTHETIC_SECRET'] = 'synthetic-not-a-real-secret'
    report = {'scope': 'Bounded synthetic probes in task-owned Linux containers; not a container escape audit',
              'readiness': docker_readiness(), 'engine': docker('version', '--format', '{{json .Server}}').stdout.strip(),
              'source_sha256': hashlib.sha256(PROBES.encode()).hexdigest(), 'runs': {}, 'inspections': []}
    names = []
    for label, file, timeout, output_limit in [('isolation','test_isolation.py',60,30000),
        ('failure','test_failure.py',20,10000),('timeout','test_slow.py',2,10000),('output_limit','test_noisy.py',20,1000)]:
        request = DockerSandboxRequest(workspace_path=str(project), command=['pytest','-q','-s',file],
            approved=True, timeout_seconds=timeout, max_output_chars=output_limit, memory_mb=256)
        task = asyncio.create_task(run_docker_sandbox_async(request))
        # Capture actual inspect while this owned run is alive, not just its flags.
        while not task.done():
            listing = await asyncio.to_thread(docker, 'ps', '--format', '{{.Names}}')
            for name in listing.stdout.splitlines():
                if name.startswith('docker-') and name not in names:
                    inspected = await asyncio.to_thread(docker, 'inspect', name)
                    if inspected.returncode == 0:
                        data = json.loads(inspected.stdout)[0]
                        if any(m.get('Source','').replace('\\','/').lower().endswith('/isolation-project') for m in data['Mounts']):
                            names.append(name)
                            report['inspections'].append({'name':name,'config_user':data['Config']['User'],
                                'host_config':{k:data['HostConfig'].get(k) for k in ('NetworkMode','ReadonlyRootfs','CapDrop','SecurityOpt','PidsLimit','Memory','MemorySwap','NanoCpus')},
                                'mounts':data['Mounts']})
            await asyncio.sleep(0.1)
        result = await task
        names.append(result.run_id)
        report['runs'][label] = result.model_dump()
        print(label, result.status, result.test_summary, flush=True)
    before = set(docker('ps','-a','--format','{{.Names}}').stdout.splitlines())
    task = asyncio.create_task(run_docker_sandbox_async(DockerSandboxRequest(workspace_path=str(project),
        command=['pytest','-q','test_slow.py'], approved=True, timeout_seconds=60, memory_mb=256)))
    live = None
    for _ in range(100):
        listing = await asyncio.to_thread(docker,'ps','--format','{{.Names}}')
        candidates = [n for n in listing.stdout.splitlines() if n.startswith('docker-') and n not in before]
        if candidates: live=candidates[0]; break
        await asyncio.sleep(0.1)
    if live is not None: names.append(live)
    task.cancel()
    try: await task
    except asyncio.CancelledError: pass
    report['cancellation'] = {'live_container_observed': live, 'remaining': owned_remaining([live] if live else [])}
    report['remaining_owned'] = owned_remaining(names)
    report['workspace_unchanged'] = (project / 'marker.txt').read_text() == 'unchanged'
    report['passed'] = (report['runs']['isolation']['status'] == 'completed'
        and report['runs']['isolation']['test_summary'].get('passed') == 6
        and report['runs']['failure']['status'] == 'failed'
        and report['runs']['timeout']['status'] == 'timed_out'
        and report['runs']['output_limit']['status'] == 'failed'
        and live is not None and not report['cancellation']['remaining']
        and not report['remaining_owned'] and report['workspace_unchanged'] and bool(report['inspections']))
    (OUT / 'isolation-report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print('isolation passed:', report['passed'], flush=True)
    return 0 if report['passed'] else 1


if __name__ == '__main__': raise SystemExit(asyncio.run(main()))
