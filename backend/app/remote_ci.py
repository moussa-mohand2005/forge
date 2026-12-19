"""Read-only GitHub CI provenance. A stale green run is never local success."""
import asyncio
import json
import os
import re
import shutil
import subprocess
from typing import Literal
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, Field

from app.sandbox import _resolve_workspace, _safe_environment


class RemoteCIRequest(BaseModel):
    repository: str = Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}$')
    run_id: int = Field(gt=0, le=2**63 - 1, strict=True)
    commit_sha: str = Field(pattern=r'^[a-f0-9]{40}$')


class RemoteCIResult(BaseModel):
    source: Literal['github_remote'] = 'github_remote'
    repository: str
    run_id: int
    requested_commit: str
    observed_commit: str | None = None
    binding_status: Literal['matched', 'mismatch', 'unavailable']
    status: str | None = None
    conclusion: str | None = None
    run_url: str | None = None
    artifacts: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    mutating: Literal[False] = False


class CurrentCIRequest(BaseModel):
    workspace_path: str = Field(min_length=1, max_length=1_000)


class CurrentCIResult(BaseModel):
    repository: str | None = None
    commit_sha: str | None = None
    remote: RemoteCIResult | None = None
    warnings: list[str] = Field(default_factory=list)
    mutating: Literal[False] = False


class GitHubReadError(Exception):
    pass


def _gh_api_json(path: str, params: dict[str, object]) -> dict:
    executable = shutil.which('gh')
    if not executable:
        raise GitHubReadError('GitHub CLI is unavailable')
    endpoint = f'/{path}' + (f'?{urlencode(params)}' if params else '')
    try:
        completed = subprocess.run([executable, 'api', '-H', 'Accept: application/vnd.github+json', endpoint],
                                   env=_safe_environment(), stdin=subprocess.DEVNULL, capture_output=True,
                                   text=True, encoding='utf-8', errors='replace', timeout=15,
                                   check=False, shell=False)
        if completed.returncode != 0 or len(completed.stdout) > 2_000_000:
            raise GitHubReadError('GitHub CLI could not read this endpoint')
        data = json.loads(completed.stdout)
        if not isinstance(data, dict):
            raise GitHubReadError('GitHub returned an invalid response')
        return data
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        raise GitHubReadError('GitHub CLI could not read this endpoint') from error


async def _github_json(path: str, params: dict[str, object] | None = None) -> dict:
    params = params or {}
    headers = {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'}
    token = os.getenv('FORGE_GITHUB_TOKEN', '')
    if token:
        headers['Authorization'] = f'Bearer {token}'
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False, headers=headers) as client:
            response = await client.get(f'https://api.github.com/{path}', params=params)
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise GitHubReadError('GitHub returned an invalid response')
            return data
    except (httpx.HTTPError, ValueError, GitHubReadError) as error:
        if token:
            raise GitHubReadError('GitHub API could not read this endpoint') from error
        # A private repository appears as 404 without a token. gh uses the user's
        # existing keyring login; Forge never reads or persists that token.
        return await asyncio.to_thread(_gh_api_json, path, params)


def _local_git_identity(workspace_path: str) -> tuple[str | None, str | None, str | None]:
    workspace = _resolve_workspace(workspace_path)
    values: list[str] = []
    for args in (['rev-parse', '--verify', 'HEAD'], ['remote', 'get-url', 'origin']):
        try:
            result = subprocess.run(['git', *args], cwd=workspace, env=_safe_environment(),
                                    stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                    encoding='utf-8', errors='replace', timeout=8, check=False, shell=False)
        except (OSError, subprocess.TimeoutExpired):
            return None, None, 'Git could not read the current project.'
        if result.returncode != 0:
            return None, None, 'A Git HEAD commit and origin remote are required.'
        values.append(result.stdout.strip())
    sha, remote = values
    if not re.fullmatch(r'[a-f0-9]{40}', sha):
        return None, None, 'The current Git commit is invalid.'
    match = re.fullmatch(r'(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([A-Za-z0-9-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?', remote)
    if not match:
        return None, sha, 'Origin is not a supported GitHub repository URL.'
    return match.group(1), sha, None


async def inspect_current_ci(request: CurrentCIRequest) -> CurrentCIResult:
    repository, sha, error = _local_git_identity(request.workspace_path)
    result = CurrentCIResult(repository=repository, commit_sha=sha)
    if error:
        result.warnings.append(error)
        return result
    allowlist = {repo.strip().lower() for repo in os.getenv('FORGE_GITHUB_REPOSITORIES', '').split(',') if repo.strip()}
    if repository is None or repository.lower() not in allowlist:
        result.warnings.append('Repository not configured in FORGE_GITHUB_REPOSITORIES. No GitHub request sent.')
        return result
    try:
        runs = (await _github_json(f'repos/{repository}/actions/runs', {'head_sha': sha, 'per_page': 20})).get('workflow_runs', [])
    except (GitHubReadError, TypeError, AttributeError):
        result.warnings.append('GitHub runs could not be read. For private repositories, sign in with gh or configure FORGE_GITHUB_TOKEN; no CI result inferred.')
        return result
    if not isinstance(runs, list):
        result.warnings.append('GitHub returned an invalid workflow run list.')
        return result
    matching = [run for run in runs if isinstance(run, dict) and type(run.get('id')) is int
                and run.get('head_sha') == sha and isinstance(run.get('repository'), dict)
                and str(run['repository'].get('full_name') or '').lower() == repository.lower()
                and str(run.get('path', '')).split('@', 1)[0] == '.github/workflows/ci.yml']
    if not matching:
        result.warnings.append('No Forge CI run was found for this exact commit.')
        return result
    latest = max(matching, key=lambda run: (str(run.get('created_at', '')), int(run['id'])))
    result.remote = await inspect_remote_ci(RemoteCIRequest(repository=repository, commit_sha=sha, run_id=latest['id']))
    return result


async def inspect_remote_ci(request: RemoteCIRequest) -> RemoteCIResult:
    result = RemoteCIResult(repository=request.repository, run_id=request.run_id,
                            requested_commit=request.commit_sha, binding_status='unavailable')
    allowlist = {repo.strip().lower() for repo in os.getenv('FORGE_GITHUB_REPOSITORIES', '').split(',') if repo.strip()}
    if request.repository.lower() not in allowlist:
        result.warnings.append('Repository not configured in FORGE_GITHUB_REPOSITORIES. No request sent.')
        return result
    base = f'repos/{request.repository}/actions/runs/{request.run_id}'
    try:
        run = await _github_json(base)
        result.observed_commit = run.get('head_sha')
        matched = (run.get('id') == request.run_id and run.get('head_sha') == request.commit_sha
                   and run.get('repository', {}).get('full_name', '').lower() == request.repository.lower()
                   and str(run.get('path', '')).split('@', 1)[0] == '.github/workflows/ci.yml')
        if not matched:
            result.binding_status = 'mismatch'
            result.warnings.append('Repository, run, commit or workflow does not match; success and artifacts withheld.')
            return result
        result.binding_status = 'matched'
        result.status = run.get('status')
        result.conclusion = run.get('conclusion')
        result.run_url = f'https://github.com/{request.repository}/actions/runs/{request.run_id}'
        artifacts = await _github_json(base + '/artifacts', {'per_page': 100})
        result.artifacts = [{'id': a['id'], 'name': str(a.get('name', ''))[:200], 'expired': bool(a.get('expired', True)),
                             'url': result.run_url + f"/artifacts/{a['id']}"}
                            for a in artifacts.get('artifacts', []) if type(a.get('id')) is int and a['id'] > 0]
        if artifacts.get('total_count', 0) > 100:
            result.warnings.append('Artifact listing limited to first 100 entries.')
    except (GitHubReadError, ValueError, KeyError, TypeError, AttributeError):
        if result.binding_status == 'matched':
            result.warnings.append('Run binding verified but artifacts could not be read; not proof of artifact availability.')
        else:
            result.warnings.append('GitHub unavailable, unauthorized, rate-limited or invalid response; no CI result inferred.')
    return result
