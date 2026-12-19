import asyncio
import json
import subprocess

import httpx
import pytest

from app.remote_ci import RemoteCIRequest, inspect_remote_ci


def test_remote_ci_binds_repository_commit_run_and_artifacts(monkeypatch):
    monkeypatch.setenv('FORGE_GITHUB_REPOSITORIES', 'owner/forge')
    seen = []

    def respond(request):
        seen.append(str(request.url))
        if request.url.path.endswith('/artifacts'):
            return httpx.Response(200, json={'total_count': 1, 'artifacts': [{'id': 9, 'name': 'coverage', 'expired': False}]})
        return httpx.Response(200, json={'id': 123, 'head_sha': 'a' * 40, 'repository': {'full_name': 'owner/forge'},
            'path': '.github/workflows/ci.yml', 'status': 'completed', 'conclusion': 'success', 'event': 'push'})

    real_client = httpx.AsyncClient
    monkeypatch.setattr('app.remote_ci.httpx.AsyncClient', lambda **kw: real_client(transport=httpx.MockTransport(respond), **kw))
    result = asyncio.run(inspect_remote_ci(RemoteCIRequest(repository='owner/forge', run_id=123, commit_sha='a' * 40)))
    assert result.binding_status == 'matched'
    assert result.conclusion == 'success'
    assert result.artifacts[0]['id'] == 9
    assert len(seen) == 2
    assert result.source == 'github_remote'


@pytest.mark.parametrize('changed', [
    {'head_sha': 'b' * 40}, {'id': 456}, {'repository': {'full_name': 'other/forge'}},
    {'path': '.github/workflows/unrelated.yml'},
])
def test_mismatched_green_run_cannot_claim_success(monkeypatch, changed):
    monkeypatch.setenv('FORGE_GITHUB_REPOSITORIES', 'owner/forge')

    def respond(request):
        assert not request.url.path.endswith('/artifacts')
        data = {'id': 123, 'head_sha': 'a' * 40, 'repository': {'full_name': 'owner/forge'},
                'path': '.github/workflows/ci.yml', 'status': 'completed', 'conclusion': 'success'}
        return httpx.Response(200, json=data | changed)

    real_client = httpx.AsyncClient
    monkeypatch.setattr('app.remote_ci.httpx.AsyncClient', lambda **kw: real_client(transport=httpx.MockTransport(respond), **kw))
    result = asyncio.run(inspect_remote_ci(RemoteCIRequest(repository='owner/forge', run_id=123, commit_sha='a' * 40)))
    assert result.binding_status == 'mismatch'
    assert result.conclusion is None
    assert result.artifacts == []


def test_unconfigured_repository_is_unavailable_not_success(monkeypatch):
    monkeypatch.delenv('FORGE_GITHUB_REPOSITORIES', raising=False)
    result = asyncio.run(inspect_remote_ci(RemoteCIRequest(repository='owner/forge', run_id=123, commit_sha='a' * 40)))
    assert result.binding_status == 'unavailable'
    assert result.conclusion is None


def test_private_repository_uses_existing_gh_login_after_anonymous_404(monkeypatch):
    monkeypatch.setenv('FORGE_GITHUB_REPOSITORIES', 'owner/forge')
    monkeypatch.delenv('FORGE_GITHUB_TOKEN', raising=False)
    real_client = httpx.AsyncClient
    monkeypatch.setattr('app.remote_ci.httpx.AsyncClient', lambda **kw: real_client(
        transport=httpx.MockTransport(lambda _: httpx.Response(404)), **kw))
    monkeypatch.setattr('app.remote_ci.shutil.which', lambda name: '/fake/gh' if name == 'gh' else None)
    commands = []

    def gh_api(command, **kwargs):
        commands.append(command)
        assert kwargs['shell'] is False
        if command[-1].endswith('/artifacts?per_page=100'):
            data = {'total_count': 1, 'artifacts': [{'id': 9, 'name': 'coverage', 'expired': False}]}
        else:
            data = {'id': 123, 'head_sha': 'a' * 40, 'repository': {'full_name': 'owner/forge'},
                    'path': '.github/workflows/ci.yml', 'status': 'completed', 'conclusion': 'success'}
        return subprocess.CompletedProcess(command, 0, json.dumps(data), '')

    monkeypatch.setattr('app.remote_ci.subprocess.run', gh_api)
    result = asyncio.run(inspect_remote_ci(RemoteCIRequest(repository='owner/forge', run_id=123, commit_sha='a' * 40)))
    assert result.binding_status == 'matched'
    assert result.conclusion == 'success'
    assert result.artifacts[0]['id'] == 9
    assert len(commands) == 2
