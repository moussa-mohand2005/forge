"""Deterministic, read-only source quality checks for local projects."""

from __future__ import annotations

import ast
import json
import os
import re
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

import app.sandbox as sandbox
from app.quality_metrics import analyze_sources


class QualityScanRequest(BaseModel):
    workspace_path: str = Field(min_length=1, max_length=1_000)


class QualityFinding(BaseModel):
    path: str
    line: int | None = Field(default=None, ge=1)
    severity: Literal["high", "medium", "low"]
    category: Literal["syntax", "security", "maintainability"]
    title: str
    detail: str
    suggestion: str


class QualityScanResult(BaseModel):
    status: Literal["completed", "failed"]
    workspace_path: str
    files_scanned: int
    findings: list[QualityFinding] = Field(default_factory=list)
    summary: dict[str, int] = Field(default_factory=dict)
    duration_ms: int
    mutating: Literal[False] = False
    metrics: dict = Field(default_factory=dict)
    skipped_files: list[dict] = Field(default_factory=list)
    scan_limited: bool = False


SUPPORTED_SUFFIXES = {
    ".py",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
}
EXCLUDED_PARTS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "build",
    "coverage",
    "__pycache__",
}
MAX_FILES = 500
MAX_FILE_BYTES = 250_000


def _relative(path: Path) -> str:
    return str(path.relative_to(sandbox.PROJECT_ROOT)).replace("\\", "/")


def _python_findings(path: Path, content: str) -> list[QualityFinding]:
    findings: list[QualityFinding] = []
    try:
        tree = ast.parse(content, filename=str(path))
    except SyntaxError as error:
        findings.append(QualityFinding(
            path=_relative(path),
            line=error.lineno or 1,
            severity="high",
            category="syntax",
            title="Python syntax error",
            detail=error.msg,
            suggestion="Fix the syntax error before running or reviewing this file.",
        ))
        return findings

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec"}:
            findings.append(QualityFinding(
                path=_relative(path),
                line=node.lineno,
                severity="high",
                category="security",
                title=f"Dynamic {node.func.id} execution",
                detail=f"{node.func.id} executes input dynamically and can lead to code execution.",
                suggestion="Replace dynamic execution with a constrained parser or an explicit allowlist.",
            ))
        if isinstance(node, ast.ExceptHandler) and isinstance(node.type, ast.Name) and node.type.id == "Exception":
            findings.append(QualityFinding(
                path=_relative(path),
                line=node.lineno,
                severity="low",
                category="maintainability",
                title="Broad exception handler",
                detail="Catching Exception can hide unrelated failures and make debugging harder.",
                suggestion="Catch the narrowest expected exception type and preserve useful context.",
            ))
    return findings


JS_SECURITY_PATTERNS = (
    (re.compile(r"\beval\s*\("), "Dynamic eval execution", "Replace eval with a safe parser or explicit dispatch."),
    (re.compile(r"\binnerHTML\s*="), "HTML injection sink", "Prefer textContent or sanitize untrusted HTML before insertion."),
    (re.compile(r"\bchild_process\.(?:exec|execFile)\s*\("), "Shell command execution", "Use an argument array and a strict command allowlist."),
)
SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?key|secret|password|passwd|token|credential)\b\s*[:=]\s*([\"'])([^\"']{12,})\2"
)
PLACEHOLDER_SECRET = re.compile(r"(?i)(example|placeholder|changeme|change[_-]?me|your[_-]|test[_-]|dummy|sample)")


def _secret_findings(path: Path, content: str) -> list[QualityFinding]:
    findings: list[QualityFinding] = []
    for line_number, line in enumerate(content.splitlines(), start=1):
        for match in SECRET_ASSIGNMENT.finditer(line):
            value = match.group(3)
            if PLACEHOLDER_SECRET.search(value):
                continue
            findings.append(QualityFinding(
                path=_relative(path),
                line=line_number,
                severity="high",
                category="security",
                title="Hardcoded secret-like value",
                detail=f"A {match.group(1)}-like value appears to be embedded directly in source code.",
                suggestion="Move the value to a secret manager or environment variable and rotate it if it is real.",
            ))
    return findings


def _javascript_findings(path: Path, content: str) -> list[QualityFinding]:
    findings: list[QualityFinding] = []
    for line_number, line in enumerate(content.splitlines(), start=1):
        for pattern, title, suggestion in JS_SECURITY_PATTERNS:
            if pattern.search(line):
                findings.append(QualityFinding(
                    path=_relative(path),
                    line=line_number,
                    severity="high",
                    category="security",
                    title=title,
                    detail="This pattern can execute or inject attacker-controlled content.",
                    suggestion=suggestion,
                ))
    return findings


def generated_content_findings(path: str, content: str) -> list[QualityFinding]:
    """High-severity security findings in model-generated file content, checked
    before that content is used. Static patterns only; nothing is executed."""
    probe = sandbox.PROJECT_ROOT / Path(path).name
    suffix = probe.suffix.lower()
    findings = _secret_findings(probe, content)
    if suffix == ".py":
        findings += _python_findings(probe, content)
    elif suffix in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}:
        findings += _javascript_findings(probe, content)
    kept = [item for item in findings if item.severity == "high" and item.category == "security"]
    for item in kept:
        item.path = path
    return kept


def _source_paths(workspace: Path, skipped: list[dict]):
    """Prune dependency directories before descending, and yield lazily."""
    def onerror(error):
        skipped.append({"path": str(error.filename), "reason": "directory_unreadable"})

    for directory, directories, filenames in os.walk(workspace, followlinks=False, onerror=onerror):
        directories[:] = sorted(
            name for name in directories
            if name not in EXCLUDED_PARTS and not name.startswith(".venv")
            and not (Path(directory) / name).is_symlink()
            and not (Path(directory) / name).is_junction()
        )
        for name in sorted(filenames):
            if Path(name).suffix.lower() in SUPPORTED_SUFFIXES:
                yield Path(directory) / name


def scan_quality(request: QualityScanRequest, *, excluded_files: set[Path] | None = None, exclude_name=None) -> QualityScanResult:
    workspace = sandbox._resolve_workspace(request.workspace_path)
    started = time.perf_counter()
    findings: list[QualityFinding] = []
    files_scanned = 0
    sources: dict[str, str] = {}
    skipped: list[dict] = []
    scan_limited = False

    for path in _source_paths(workspace, skipped):
        if files_scanned >= MAX_FILES:
            scan_limited = True
            break
        if (excluded_files and path in excluded_files) or (exclude_name and any(exclude_name(part) for part in path.relative_to(workspace).parts)):
            skipped.append({'path': str(path.relative_to(workspace)), 'reason': 'sensitive_filename_policy'})
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(workspace):
            skipped.append({"path": str(path.relative_to(workspace)), "reason": "link_or_outside_workspace"})
            continue
        if any(part in EXCLUDED_PARTS for part in path.relative_to(workspace).parts):
            continue
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                skipped.append({"path": str(path.relative_to(workspace)), "reason": "file_size_limit"})
                continue
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            skipped.append({"path": str(path.relative_to(workspace)), "reason": "unreadable_or_non_utf8"})
            continue

        files_scanned += 1
        sources[path.relative_to(workspace).as_posix()] = content
        findings.extend(_secret_findings(path, content))
        if path.suffix.lower() == ".py":
            findings.extend(_python_findings(path, content))
        else:
            findings.extend(_javascript_findings(path, content))

    summary = {
        "high": sum(item.severity == "high" for item in findings),
        "medium": sum(item.severity == "medium" for item in findings),
        "low": sum(item.severity == "low" for item in findings),
    }
    metrics = analyze_sources(sources)
    metrics["input_scope"] = {"scan_limited": scan_limited, "skipped_files": len(skipped)}
    if scan_limited or skipped:
        metrics["technical_debt_proxy"]["measurement_incomplete"] = True
    return QualityScanResult(
        status="completed",
        workspace_path=str(workspace.relative_to(sandbox.PROJECT_ROOT)) or ".",
        files_scanned=files_scanned,
        findings=findings,
        summary=summary,
        duration_ms=round((time.perf_counter() - started) * 1000),
        metrics=metrics,
        skipped_files=skipped,
        scan_limited=scan_limited,
    )
