"""Read-only project security audit; sensitive files are detected by name only."""

from __future__ import annotations

import time
import json
import os
import re
from pathlib import Path

from pydantic import BaseModel, Field

import app.sandbox as sandbox
from app.quality import QualityFinding, QualityScanRequest, scan_quality


class SecurityAuditRequest(BaseModel):
    workspace_path: str = Field(min_length=1, max_length=1_000)


class SensitiveFile(BaseModel):
    path: str
    reason: str
    severity: str = "high"


class SecurityAuditResult(BaseModel):
    status: str
    workspace_path: str
    files_checked: int
    sensitive_files: list[SensitiveFile] = Field(default_factory=list)
    quality_findings: list[QualityFinding] = Field(default_factory=list)
    summary: dict[str, int]
    duration_ms: int
    mutating: bool = False
    scan_limited: bool = False
    skipped_files: int = 0


SENSITIVE_NAMES = {".env", ".env.local", ".env.production", ".npmrc", ".pypirc"}
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".crt"}
SENSITIVE_WORDS = ("secret", "credential", "password", "passwd")
MAX_FILES = 1_000


def sensitive_name(name: str) -> bool:
    name = name.lower()
    return (name in SENSITIVE_NAMES | {'.ssh', '.aws'} or name.startswith('.env.')
            or Path(name).suffix in SENSITIVE_SUFFIXES or any(word in name for word in SENSITIVE_WORDS))


def _dependency_findings(path: Path) -> list[QualityFinding]:
    """Flag dependency-manifest patterns that require supply-chain review.

    This is a read-only heuristic. It never resolves, installs, or executes a
    dependency and intentionally reports the manifest path rather than values.
    """
    findings: list[QualityFinding] = []
    name = path.name.lower()
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return findings

    if name == "package.json":
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            return findings
        scripts = data.get("scripts", {}) if isinstance(data, dict) else {}
        if isinstance(scripts, dict) and any(key.lower() in {"preinstall", "install", "postinstall", "prepare"} for key in scripts):
            findings.append(QualityFinding(
                path=_relative(path),
                severity="medium",
                category="security",
                title="Dependency lifecycle script",
                detail="A package lifecycle hook can execute during installation and requires manual review.",
                suggestion="Review the hook and pin trusted dependencies before installation.",
            ))
        sections = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
        for section in sections:
            values = data.get(section, {}) if isinstance(data, dict) else {}
            if not isinstance(values, dict):
                continue
            if any(isinstance(value, str) and (value.startswith(("git+", "git://", "http://", "https://", "file:", "link:", "workspace:")) or value.strip() in {"*", "latest"}) for value in values.values()):
                findings.append(QualityFinding(
                    path=_relative(path),
                    severity="medium",
                    category="security",
                    title="Unpinned or remote dependency source",
                    detail="A dependency uses a remote, local, workspace, wildcard, or latest source instead of a normal pinned registry range.",
                    suggestion="Review the source, prefer a trusted registry and lockfile, and pin a reviewed version.",
                ))
                break
    elif name in {"requirements.txt", "requirements.in"}:
        if any(line.strip().startswith(("http://", "https://", "git+", "--extra-index-url", "--trusted-host")) for line in content.splitlines()):
            findings.append(QualityFinding(
                path=_relative(path),
                severity="medium",
                category="security",
                title="Unpinned or remote dependency source",
                detail="The Python dependency manifest contains a direct URL or alternate package source.",
                suggestion="Review the source, prefer a trusted index and lockfile, and pin a reviewed version.",
            ))
        for number, line in enumerate(content.splitlines(), 1):
            value = line.split('#', 1)[0].split(';', 1)[0].strip()
            if value and not value.startswith(('-', 'http:', 'https:', 'git+')) and not re.search(r'==[^,*\s]+(?:\s|$)', value):
                findings.append(QualityFinding(path=_relative(path), line=number, severity='medium', category='security',
                    title='Unpinned Python dependency', detail='Version range or missing exact version requires lock/provenance review; not a CVE finding.',
                    suggestion='Use a reviewed lockfile with exact versions and hashes for reproducible installation.'))
    elif path.suffix.lower() in {'.yml', '.yaml'} and '.github' in path.parts and 'workflows' in path.parts:
        for number, line in enumerate(content.splitlines(), 1):
            match = re.search(r'\buses:\s*([^\s#]+)', line)
            if match and not match.group(1).startswith('./') and not re.search(r'@[0-9a-fA-F]{40}$', match.group(1)):
                findings.append(QualityFinding(path=_relative(path), line=number, severity='medium', category='security',
                    title='Mutable GitHub Action reference', detail='Action tag or unpinned source is mutable; this is not proof that the action is malicious.',
                    suggestion='Pin the reviewed upstream action to a verified full commit SHA and maintain updates.'))
        if 'pull_request_target' in content and 'actions/checkout' in content:
            findings.append(QualityFinding(path=_relative(path), severity='high', category='security',
                title='Privileged PR workflow requires review', detail='Privileged PR trigger and checkout coexist; inspect ref, secrets and permissions.',
                suggestion='Never check out or execute untrusted PR code with privileged credentials.'))
    return findings


def _relative(path: Path) -> str:
    return str(path.relative_to(sandbox.PROJECT_ROOT)).replace("\\", "/")


def audit_security(request: SecurityAuditRequest) -> SecurityAuditResult:
    workspace = sandbox._resolve_workspace(request.workspace_path)
    started = time.perf_counter()
    sensitive_files: list[SensitiveFile] = []
    dependency_findings: list[QualityFinding] = []
    files_checked = 0
    skipped = []
    limited = False
    def candidates():
        for directory, directories, names in os.walk(workspace, followlinks=False, onerror=lambda error: skipped.append('directory_unreadable')):
            directories[:] = sorted(name for name in directories if name not in {'.git', 'node_modules', 'venv', 'dist', 'build', '__pycache__', 'runtime', '.pytest_cache'}
                                    and not name.startswith('.venv') and not (Path(directory) / name).is_symlink()
                                    and not (Path(directory) / name).is_junction())
            for name in sorted(names):
                yield Path(directory) / name
    for path in candidates():
        if files_checked >= MAX_FILES:
            limited = True
            break
        if path.is_symlink() or not path.resolve().is_relative_to(workspace):
            skipped.append('linked_file')
            continue
        if not path.is_file():
            continue
        files_checked += 1
        if path.name.lower() in {"package.json", "requirements.txt", "requirements.in"} or (path.suffix.lower() in {'.yml', '.yaml'} and '.github' in path.parts):
            if path.stat().st_size <= 250_000:
                dependency_findings.extend(_dependency_findings(path))
            else:
                skipped.append('manifest_size_limit')
        name = path.name.lower()
        reason: str | None = None
        if name in SENSITIVE_NAMES:
            reason = "Configuration filename may contain secrets. Content was not read."
        elif path.suffix.lower() in SENSITIVE_SUFFIXES:
            reason = "Certificate or private-key filename requires manual review. Content was not read."
        elif any(word in name for word in SENSITIVE_WORDS):
            reason = "Filename suggests credentials or secrets. Content was not read."
        if reason:
            sensitive_files.append(SensitiveFile(path=_relative(path), reason=reason))

    excluded = {sandbox.PROJECT_ROOT / item.path for item in sensitive_files}
    quality = scan_quality(QualityScanRequest(workspace_path=request.workspace_path), excluded_files=excluded, exclude_name=sensitive_name)
    quality.findings.extend(dependency_findings)
    quality.summary = {
        "high": sum(item.severity == "high" for item in quality.findings),
        "medium": sum(item.severity == "medium" for item in quality.findings),
        "low": sum(item.severity == "low" for item in quality.findings),
    }
    summary = {
        "sensitive_files": len(sensitive_files),
        "quality_high": quality.summary.get("high", 0),
        "quality_medium": quality.summary.get("medium", 0),
        "quality_low": quality.summary.get("low", 0),
    }
    return SecurityAuditResult(
        status="completed",
        workspace_path=quality.workspace_path,
        files_checked=files_checked,
        sensitive_files=sensitive_files,
        quality_findings=quality.findings,
        summary=summary,
        duration_ms=round((time.perf_counter() - started) * 1000),
        scan_limited=limited or quality.scan_limited,
        skipped_files=len(skipped) + len(quality.skipped_files),
    )
