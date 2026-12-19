from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.sandbox import SandboxResult
import app.generated_tests as generated_tests
import app.sandbox as sandbox


def set_test_root(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)


def test_generated_test_execution_requires_approval(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    response = TestClient(app).post(
        "/api/tests/validate",
        json={
            "workspace_path": ".",
            "test_path": "src/generated.test.ts",
            "test_code": "test('ok', () => expect(true).toBe(true));",
            "approved": False,
        },
    )

    assert response.status_code == 409


def test_generated_test_runner_matches_file_type(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    (tmp_path / "src").mkdir()
    response = TestClient(app).post(
        "/api/tests/validate",
        json={
            "workspace_path": ".",
            "test_path": "src/generated.py",
            "test_code": "def test_ok(): assert True",
            "runner": "npm",
            "approved": True,
        },
    )

    assert response.status_code == 422


def test_generated_test_is_temporary_and_runs_through_sandbox(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    (tmp_path / "src").mkdir()
    observed = {}

    async def fake_run(request):
        observed["command"] = request.command
        observed["files"] = list(tmp_path.rglob(".forge-generated-*"))
        return SandboxResult(
            run_id="run-1",
            status="completed",
            exit_code=0,
            stdout="1 passed",
            command=request.command,
            workspace_path=".",
        )

    monkeypatch.setattr("app.generated_tests.run_docker_sandbox_async", fake_run, raising=False)
    response = TestClient(app).post(
        "/api/tests/validate",
        json={
            "workspace_path": ".",
            "test_path": "src/generated.test.ts",
            "test_code": "test('ok', () => expect(true).toBe(true));",
            "approved": True,
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert response.json()["run_id"] == "run-1"
    assert observed["command"][0:3] == ["npm", "test", "--"]
    assert observed["files"]
    assert not list(tmp_path.rglob(".forge-generated-*"))


def test_generated_test_can_request_coverage(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    (tmp_path / "src").mkdir()
    observed = {}

    async def fake_run(request):
        observed["command"] = request.command
        return SandboxResult(run_id="run-coverage", status="completed", exit_code=0, command=request.command, workspace_path=".")

    monkeypatch.setattr("app.generated_tests.run_docker_sandbox_async", fake_run, raising=False)
    response = TestClient(app).post(
        "/api/tests/validate",
        json={
            "workspace_path": ".",
            "test_path": "src/generated.test.ts",
            "test_code": "test('ok', () => expect(true).toBe(true));",
            "approved": True,
            "coverage": True,
        },
    )

    assert response.status_code == 200
    assert observed["command"][-1] == "--coverage"


def test_direct_generated_helper_requires_approval_before_writing(tmp_path, monkeypatch):
    import asyncio
    import pytest
    set_test_root(tmp_path, monkeypatch)
    request = generated_tests.GeneratedTestRequest(workspace_path='.', test_path='test_generated.py',
        test_code='def test_value(): assert True', runner='pytest', approved=False)
    with pytest.raises(ValueError, match='approval'):
        asyncio.run(generated_tests.run_generated_test(request))
    assert list(tmp_path.iterdir()) == []


def test_generated_file_parent_must_remain_inside_workspace(tmp_path, monkeypatch):
    import asyncio
    import pytest
    set_test_root(tmp_path, monkeypatch)
    project = tmp_path / 'project'; project.mkdir()
    outside = tmp_path / 'outside'; outside.mkdir()
    try:
        import os
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(outside), str(project / 'linked'))
        else: (project / 'linked').symlink_to(outside, target_is_directory=True)
    except OSError: pytest.skip('OS does not permit creating a test symlink')
    request = generated_tests.GeneratedTestRequest(workspace_path='project', test_path='linked/test_generated.py',
        test_code='def test_value(): assert True', runner='pytest', approved=True)
    with pytest.raises(ValueError):
        asyncio.run(generated_tests.run_generated_test(request))
    assert list(outside.iterdir()) == []


def test_python_test_generation_does_not_request_javascript(monkeypatch):
    import asyncio
    from app import llm_client
    from app.schemas import TestGenerationRequest
    observed = {}
    async def completion(client, base, payload, model):
        observed.update(payload)
        return {'choices': [{'message': {'content': '{"test_code":"def test_value(): assert True","explanation":"fixture"}'}, 'finish_reason': 'stop'}], 'usage': {}}
    monkeypatch.setattr(llm_client, 'generate_completion', completion)
    asyncio.run(llm_client.generate_tests(TestGenerationRequest(file_path='subject.py', file_content='def add(a,b): return a+b')))
    assert 'pytest' in observed['messages'][0]['content']
    assert 'Generate focused TypeScript or JavaScript' not in observed['messages'][0]['content']
    assert observed.get('response_format', {}).get('type') == 'json_object'
    assert set(observed['response_format']['schema']['required']) == {'test_code', 'explanation'}


def test_python_coverage_selects_only_the_generated_file(tmp_path, monkeypatch):
    from _pytest.config import get_config
    monkeypatch.setenv('PYTEST_DISABLE_PLUGIN_AUTOLOAD','1')
    request = generated_tests.GeneratedTestRequest(workspace_path='.', test_path='test_generated.py',
        test_code='def test_value(): assert True', runner='pytest', approved=True, coverage=True)
    command = generated_tests._command_for(request, tmp_path/'test_generated.py', tmp_path)
    config = get_config()
    config.pluginmanager.import_plugin('pytest_cov.plugin')
    try:
        config.parse(command[1:])
        assert config.args == ['test_generated.py']
    finally:
        # Parsing --cov makes pytest-cov start a coverage collector during
        # pytest_load_initial_conftests. Without a full session its matching
        # pytest_unconfigure stop never runs, so the collector leaks onto the
        # global stack and crashes a surrounding --cov run. Stop it here while
        # it is still the top of the stack (a valid LIFO pop).
        cov_plugin = config.pluginmanager.get_plugin('_cov')
        if cov_plugin is not None and cov_plugin.cov_controller is not None:
            cov_plugin.cov_controller.cov.stop()
        config._ensure_unconfigure()


def test_typescript_generation_retries_unterminated_test_code(monkeypatch):
    import asyncio
    import json
    from app import llm_client
    from app.schemas import TestGenerationRequest

    invalid = "import { it } from 'vitest';\nit('unfinished"
    valid = "import { add } from '../src/subject';\nit('adds', () => expect(add(1, 2)).toBe(3));"
    responses = iter((invalid, valid))
    prompts = []

    async def completion(client, base, payload, model):
        assert "continue_final_message" not in payload
        prompts.append(payload["messages"][-1]["content"])
        payload["continue_final_message"] = True
        content = json.dumps({"test_code": next(responses), "explanation": "Checks addition."})
        return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}

    monkeypatch.setattr(llm_client, "generate_completion", completion)
    request = TestGenerationRequest(file_path="src/subject.ts", file_content="export const add = (a: number, b: number) => a + b;")

    result = asyncio.run(llm_client.generate_tests(request))

    assert result["test_code"] == "import { expect, it } from 'vitest';\n" + valid.replace("'../src/subject'", '"./subject"')
    assert len(prompts) == 2
    assert "Unterminated string literal" in prompts[1]


def test_generated_parent_cannot_be_replaced_during_create(tmp_path, monkeypatch):
    import asyncio, os, pytest
    if os.name != 'nt': pytest.skip('Windows junction race regression')
    import _winapi
    set_test_root(tmp_path, monkeypatch)
    project = tmp_path/'project'; project.mkdir()
    parent=project/'tests'; parent.mkdir()
    outside=tmp_path/'outside'; outside.mkdir()
    original_open=Path.open
    def raced_open(path, *args, **kwargs):
        if path.name.startswith('test_forge_generated_') and args and args[0]=='x':
            try:
                parent.rename(project/'moved')
                _winapi.CreateJunction(str(outside),str(parent))
            except OSError: pass  # A pinned parent must refuse the replacement.
        return original_open(path,*args,**kwargs)
    async def fake_run(request):
        return SandboxResult(run_id='fixture',status='completed',exit_code=0,command=request.command,workspace_path='project')
    monkeypatch.setattr(Path,'open',raced_open)
    monkeypatch.setattr(generated_tests,'run_docker_sandbox_async',fake_run)
    request=generated_tests.GeneratedTestRequest(workspace_path='project',test_path='tests/test_value.py',
        test_code='def test_value(): assert True',runner='pytest',approved=True)
    asyncio.run(generated_tests.run_generated_test(request))
    assert list(outside.iterdir())==[]
    assert parent.is_dir() and not parent.is_junction()
