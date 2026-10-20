"""Read-only GitHub CI provenance. A stale green run is never local success."""
import os
from typing import Literal

import httpx
from pydantic import BaseModel, Field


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


async def inspect_remote_ci(request: RemoteCIRequest) -> RemoteCIResult:
    result = RemoteCIResult(repository=request.repository, run_id=request.run_id,
                            requested_commit=request.commit_sha, binding_status='unavailable')
    allowlist = {repo.strip().lower() for repo in os.getenv('FORGE_GITHUB_REPOSITORIES', '').split(',') if repo.strip()}
    if request.repository.lower() not in allowlist:
        result.warnings.append('Repository not configured in FORGE_GITHUB_REPOSITORIES. No request sent.')
        return result
    headers = {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'}
    token = os.getenv('FORGE_GITHUB_TOKEN', '')
    if token:
        headers['Authorization'] = f'Bearer {token}'
    base = f'https://api.github.com/repos/{request.repository}/actions/runs/{request.run_id}'
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False, headers=headers) as client:
            response = await client.get(base)
            response.raise_for_status()
            run = response.json()
            result.observed_commit = run.get('head_sha')
            matched = (run.get('id') == request.run_id and run.get('head_sha') == request.commit_sha
                       and run.get('repository', {}).get('full_name', '').lower() == request.repository.lower()
                       and run.get('path') == '.github/workflows/ci.yml')
            if not matched:
                result.binding_status = 'mismatch'
                result.warnings.append('Repository, run, commit or workflow does not match; success and artifacts withheld.')
                return result
            result.binding_status = 'matched'
            result.status = run.get('status')
            result.conclusion = run.get('conclusion')
            result.run_url = f'https://github.com/{request.repository}/actions/runs/{request.run_id}'
            artifact_response = await client.get(base + '/artifacts', params={'per_page': 100})
            artifact_response.raise_for_status()
            artifacts = artifact_response.json()
            result.artifacts = [{'id': a['id'], 'name': str(a.get('name', ''))[:200], 'expired': bool(a.get('expired', True)),
                                 'url': result.run_url + f"/artifacts/{a['id']}"}
                                for a in artifacts.get('artifacts', []) if type(a.get('id')) is int and a['id'] > 0]
            if artifacts.get('total_count', 0) > 100:
                result.warnings.append('Artifact listing limited to first 100 entries.')
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        if result.binding_status == 'matched':
            result.warnings.append('Run binding verified but artifacts could not be read; not proof of artifact availability.')
        else:
            result.warnings.append('GitHub unavailable, unauthorized, rate-limited or invalid response; no CI result inferred.')
    return result
