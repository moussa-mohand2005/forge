"""Bounded, read-only inventory of a local project workspace."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import time
import tomllib

from pydantic import BaseModel, Field

import app.sandbox as sandbox
from app.sandbox import PROJECT_ROOT, _resolve_workspace
from app.project_intelligence import ProjectSymbol, extract_structure


MAX_FILES = 500
MAX_FILE_BYTES = 2_000_000
MAX_STRUCTURE_FILES = 200
MAX_TOTAL_SOURCE_BYTES = 10_000_000
MAX_SYMBOLS_PER_FILE = 100
MAX_SCAN_SECONDS = 2.0
SKIP_DIRECTORIES = {
    ".git", ".hg", ".svn", "node_modules", "dist", "build", "coverage",
    ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache",
}
SENSITIVE_NAMES = {
    ".env", ".env.local", ".env.production", ".env.development",
    "id_rsa", "id_ed25519", "credentials.json",
}
CONFIG_NAMES = {
    "package.json", "tsconfig.json", "vite.config.ts", "vite.config.js",
    "pyproject.toml", "pytest.ini", "tox.ini", "setup.cfg", "requirements.txt",
    "dockerfile", "docker-compose.yml", "docker-compose.yaml",
}
LANGUAGES = {
    ".py": "Python", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".json": "JSON", ".toml": "TOML", ".yml": "YAML", ".yaml": "YAML",
    ".md": "Markdown", ".css": "CSS", ".html": "HTML", ".sh": "Shell", ".ps1": "PowerShell",
}


class ProjectManifestRequest(BaseModel):
    workspace_path: str = Field(min_length=1, max_length=1_000)


class ManifestFile(BaseModel):
    path: str
    language: str
    size_bytes: int
    kind: str
    symbols: list[ProjectSymbol] = Field(default_factory=list)


class DetectedFramework(BaseModel):
    name: str
    evidence: list[str] = Field(default_factory=list)


class ProjectDependency(BaseModel):
    name: str
    source: str


class ProjectManifest(BaseModel):
    workspace_path: str
    files_scanned: int
    truncated: bool
    languages: dict[str, int]
    config_files: list[str]
    test_files: list[str]
    files: list[ManifestFile]
    frameworks: list[DetectedFramework] = Field(default_factory=list)
    dependencies: list[ProjectDependency] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def _kind(path: Path, name: str) -> str:
    lower = name.lower()
    if lower in CONFIG_NAMES:
        return "config"
    if "test" in lower or any(part.lower() in {"test", "tests", "spec", "specs"} for part in path.parts):
        return "test"
    if path.suffix.lower() in {".md", ".txt"}:
        return "documentation"
    return "source"


FRAMEWORK_RULES: dict[str, tuple[str, ...]] = {
    "React": ("react", "react-dom"),
    "Vite": ("vite",),
    "Express": ("express",),
    "Fastify": ("fastify",),
    "Next.js": ("next",),
    "FastAPI": ("fastapi",),
    "Flask": ("flask",),
    "Django": ("django",),
}


def _dependency_names(path: Path) -> tuple[list[ProjectDependency], list[str]]:
    try:
        if path.name == "package.json":
            data = json.loads(path.read_text(encoding="utf-8"))
            sections = ["dependencies", "devDependencies", "peerDependencies"]
            dependencies = [
                ProjectDependency(name=name, source=section)
                for section in sections
                for name in sorted(data.get(section, {}))
                if isinstance(data.get(section, {}), dict)
            ]
            return dependencies, []
        if path.name == "pyproject.toml":
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            values = data.get("project", {}).get("dependencies", [])
            names = [str(value).split("[", 1)[0].split("=", 1)[0].split(">", 1)[0].split("<", 1)[0].strip() for value in values]
            return [ProjectDependency(name=name, source="pyproject.toml") for name in sorted(filter(None, names))], []
        if path.name == "requirements.txt":
            names = []
            for line in path.read_text(encoding="utf-8").splitlines():
                value = line.strip()
                if value and not value.startswith(("#", "-")):
                    names.append(value.split("[", 1)[0].split("=", 1)[0].split(">", 1)[0].split("<", 1)[0].strip())
            return [ProjectDependency(name=name, source="requirements.txt") for name in sorted(filter(None, names))], []
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, tomllib.TOMLDecodeError, AttributeError, TypeError):
        return [], [f"{path.name}: config_parse_error"]
    return [], []


def _frameworks(dependencies: list[ProjectDependency]) -> list[DetectedFramework]:
    names = {item.name.lower(): item.source for item in dependencies}
    detected = []
    for framework, candidates in FRAMEWORK_RULES.items():
        evidence = [f"{candidate} ({names[candidate]})" for candidate in candidates if candidate in names]
        if evidence:
            detected.append(DetectedFramework(name=framework, evidence=evidence))
    return detected


def build_manifest(request: ProjectManifestRequest) -> ProjectManifest:
    workspace = _resolve_workspace(request.workspace_path)
    entries: list[ManifestFile] = []
    language_counts: Counter[str] = Counter()
    config_files: list[str] = []
    test_files: list[str] = []
    truncated = False
    warnings: list[str] = []
    dependencies: list[ProjectDependency] = []
    structure_files = 0
    total_source_bytes = 0
    started = time.monotonic()

    for path in sorted(workspace.rglob("*")):
        if len(entries) >= MAX_FILES:
            truncated = True
            break
        if time.monotonic() - started > MAX_SCAN_SECONDS:
            truncated = True
            warnings.append("scan_budget_exceeded")
            break
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(workspace)
        if any(part.lower() in SKIP_DIRECTORIES for part in relative.parts):
            continue
        name = path.name.lower()
        if name in SENSITIVE_NAMES or name.startswith(".env."):
            continue
        language = LANGUAGES.get(path.suffix.lower())
        if language is None:
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size > MAX_FILE_BYTES:
            continue
        normalized = relative.as_posix()
        kind = _kind(relative, path.name)
        symbols: list[ProjectSymbol] = []
        if kind == "config":
            config_dependencies, config_warnings = _dependency_names(path)
            dependencies.extend(config_dependencies)
            warnings.extend(f"{normalized}: {warning.split(': ', 1)[-1]}" for warning in config_warnings)
        if language in {"Python", "JavaScript", "TypeScript"} and structure_files < MAX_STRUCTURE_FILES and total_source_bytes + size <= MAX_TOTAL_SOURCE_BYTES:
            try:
                content = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                warnings.append(f"{normalized}: source_read_error")
            else:
                extraction = extract_structure(normalized, language, content, MAX_SYMBOLS_PER_FILE)
                symbols = extraction.symbols
                warnings.extend(extraction.warnings)
                structure_files += 1
                total_source_bytes += size
        entries.append(ManifestFile(path=normalized, language=language, size_bytes=size, kind=kind, symbols=symbols))
        language_counts[language] += 1
        if kind == "config":
            config_files.append(normalized)
        if kind == "test":
            test_files.append(normalized)

    return ProjectManifest(
        workspace_path=str(workspace.relative_to(sandbox.PROJECT_ROOT)) or ".",
        files_scanned=len(entries),
        truncated=truncated,
        languages=dict(sorted(language_counts.items())),
        config_files=sorted(config_files),
        test_files=sorted(test_files),
        files=entries,
        frameworks=_frameworks(dependencies),
        dependencies=sorted({(item.name, item.source): item for item in dependencies}.values(), key=lambda item: (item.name.lower(), item.source)),
        warnings=sorted(set(warnings))[:100],
    )
