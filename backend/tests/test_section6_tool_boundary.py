import asyncio
import app.sandbox as sandbox
import app.docker_sandbox as docker
import app.tools as tools


def test_agent_sandbox_never_falls_back_to_host_when_docker_is_down(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox,'PROJECT_ROOT',tmp_path)
    monkeypatch.setattr(sandbox,'AUDIT_DIR',tmp_path/'audit')
    monkeypatch.setattr(sandbox,'AUDIT_FILE',tmp_path/'audit/sandbox.jsonl')
    monkeypatch.setattr(docker,'docker_readiness',lambda image:{'ready':False,'reason':'docker_engine_unavailable'})
    async def forbidden(*args,**kwargs): raise AssertionError('Untrusted agent tests reached the host runner')
    monkeypatch.setattr(tools,'run_sandbox',forbidden,raising=False)
    result=asyncio.run(tools.call_tool(tools.ToolCallRequest(name='sandbox.run',
        payload={'command':['pytest','--version']},approved=True)))
    assert result['result']['status']=='rejected'
    assert 'docker_engine_unavailable' in result['result']['stderr']
