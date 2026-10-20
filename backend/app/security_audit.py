"""Read-only project security audit; sensitive files are detected by name only."""

from __future__ import annotations

import time
import json
from pathlib import Path
from typing import Any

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


SENSITIVE_NAMES = {".env", ".env.local", ".env.production", ".npmrc", ".pypirc"}
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".crt"}
SENSITIVE_WORDS = ("secret", "credential", "password", "passwd")
MAX_FILES = 1_000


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
    return findings


def _relative(path: Path) -> str:
    return str(path.relative_to(sandbox.PROJECT_ROOT)).replace("\\", "/")


def audit_security(request: SecurityAuditRequest) -> SecurityAuditResult:
    workspace = sandbox._resolve_workspace(request.workspace_path)
    started = time.perf_counter()
    sensitive_files: list[SensitiveFile] = []
    dependency_findings: list[QualityFinding] = []
    files_checked = 0
    for path in sorted(workspace.rglob("*")):
        if files_checked >= MAX_FILES:
            break
        if not path.is_file():
            continue
        files_checked += 1
        if path.name.lower() in {"package.json", "requirements.txt", "requirements.in"}:
            dependency_findings.extend(_dependency_findings(path))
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

    quality = scan_quality(QualityScanRequest(workspace_path=request.workspace_path))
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
    )
