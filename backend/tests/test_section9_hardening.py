import json

from app.security import StreamingRedactor, redact_sensitive_text


def test_json_hf_and_every_stream_boundary_hide_synthetic_secret():
    value = 'hf_' + 'SyntheticCanaryAbc123' * 2
    text = json.dumps({'api_key': value}) + '\n'
    assert value not in redact_sensitive_text(text)
    for split in range(len(text) + 1):
        redactor = StreamingRedactor()
        output = redactor.feed(text[:split]) + redactor.feed(text[split:]) + redactor.finish()
        assert value not in output
    redactor = StreamingRedactor()
    prefix = redactor.feed('{"password":"alpha beta"}')
    output = prefix + redactor.finish()
    assert 'alpha' not in output
    assert 'beta' not in output


def test_audit_uses_current_trace_and_redacts_bearer_canary(tmp_path, monkeypatch):
    from app.audit import record_audit_event
    from app.observability import current_trace_id, trace_run
    import app.sandbox as sandbox

    monkeypatch.setattr(sandbox, 'PROJECT_ROOT', tmp_path)
    with trace_run('request'):
        trace = current_trace_id()
        record_audit_event('tool.denied', 'denied', reason='Bearer SyntheticCanaryAbc123')
        record_audit_event('tool.denied', 'denied', reason='{"password": "alpha beta"}')
    text = (tmp_path / 'backend/runtime/audit/events.jsonl').read_text(encoding='utf-8')
    event = json.loads(text.splitlines()[0])
    assert event['request_id'] == trace
    assert 'SyntheticCanaryAbc123' not in text
    assert 'alpha' not in text


def test_source_prompts_do_not_forward_fake_secrets():
    from app.llm_client import build_messages
    from app.schemas import ChatRequest
    text = '\n'.join(message['content'] for message in build_messages(ChatRequest(
        message='Explain the code', file_content='API_KEY="SyntheticCanaryAbc123"')))
    assert 'SyntheticCanaryAbc123' not in text


def test_python_unpinned_dependencies_and_workflow_actions_are_audited(tmp_path, monkeypatch):
    from app.security_audit import SecurityAuditRequest, audit_security
    import app.sandbox as sandbox

    monkeypatch.setattr(sandbox, 'PROJECT_ROOT', tmp_path)
    (tmp_path / 'requirements.txt').write_text('requests>=2\nflask\npytest==9.0.2\n', encoding='utf-8')
    workflows = tmp_path / '.github/workflows'
    workflows.mkdir(parents=True)
    (workflows / 'ci.yml').write_text('steps:\n  - uses: actions/checkout@v4\n', encoding='utf-8')
    (tmp_path / 'node_modules').mkdir()
    (tmp_path / 'node_modules/package.json').write_text('{"scripts":{"postinstall":"bad"}}', encoding='utf-8')
    report = audit_security(SecurityAuditRequest(workspace_path='.'))
    titles = {item.title for item in report.quality_findings}
    assert 'Unpinned Python dependency' in titles
    assert 'Mutable GitHub Action reference' in titles
    assert 'Dependency lifecycle script' not in titles


def test_sensitive_source_is_not_read_by_security_audit(tmp_path, monkeypatch):
    from pathlib import Path
    from app.security_audit import SecurityAuditRequest, audit_security
    import app.sandbox as sandbox
    monkeypatch.setattr(sandbox, 'PROJECT_ROOT', tmp_path)
    (tmp_path / 'secrets.py').write_text('password="SyntheticCanaryAbc123"', encoding='utf-8')
    (tmp_path / 'runtime').mkdir()
    (tmp_path / 'runtime/credentials.py').write_text('password="SyntheticCanaryAbc123"', encoding='utf-8')
    original = Path.read_text
    def guarded(path, *args, **kwargs):
        if path.name in {'secrets.py', 'credentials.py'}:
            raise AssertionError('sensitive source was opened')
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'read_text', guarded)
    report = audit_security(SecurityAuditRequest(workspace_path='.'))
    assert report.sensitive_files[0].path == 'secrets.py'


def test_workspace_proposal_write_and_failure_have_correlated_audit(tmp_path, monkeypatch):
    from threading import Lock
    from types import SimpleNamespace
    from app.observability import trace_run, current_trace_id
    from app.proposal_edits import apply_approved_changes
    from app.errors import SafeAPIError
    import app.sandbox as sandbox
    import pytest
    monkeypatch.setattr(sandbox, 'PROJECT_ROOT', tmp_path)
    root = tmp_path / 'workspace'
    root.mkdir()
    change = SimpleNamespace(path='new.py', content='print(42)\n', expected_version=None)
    with trace_run('request'):
        trace = current_trace_id()
        apply_approved_changes(root, [change], Lock())
        with pytest.raises(SafeAPIError):
            apply_approved_changes(root, [change], Lock())
    events = [json.loads(line) for line in (tmp_path / 'backend/runtime/audit/events.jsonl').read_text(encoding='utf-8').splitlines()]
    assert all(event['request_id'] == trace for event in events)
    assert {event['status'] for event in events} >= {'completed', 'failed'}
    assert all('print(42)' not in json.dumps(event) for event in events)


def test_mcp_rejected_mutation_gets_payload_free_audit(tmp_path, monkeypatch):
    import asyncio
    from app.mcp_server import handle_rpc
    import app.sandbox as sandbox
    monkeypatch.setattr(sandbox, 'PROJECT_ROOT', tmp_path)
    monkeypatch.delenv('FORGE_MCP_ALLOW_MUTATIONS', raising=False)
    result = asyncio.run(handle_rpc({'jsonrpc':'2.0','id':7,'method':'tools/call',
        'params':{'name':'sandbox.run','arguments':{'workspace_path':'.','command':['pytest','--version'],'approved':True}}}))
    assert result['error']['code'] == -32001
    events = [json.loads(line) for line in (tmp_path / 'backend/runtime/audit/events.jsonl').read_text(encoding='utf-8').splitlines()]
    assert events[-1]['status'] == 'denied'
    assert len(events[-1]['request_id']) == 32
