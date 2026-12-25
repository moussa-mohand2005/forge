"""Read eligible files in a registered workspace, with or without Git."""

import re
from pathlib import Path

from pathspec import GitIgnoreSpec

from app.errors import SafeAPIError
from app.rag_chunks import GRAMMARS
from app.security import redact_sensitive_text
from app.workspace_files import MAX_BYTES, allowed, target_path

SUFFIXES = set(GRAMMARS) | {".md", ".markdown", ".txt", ".rst", ".css", ".html"}
EXCLUDED = {
    ".hg",
    ".svn",
    ".next",
    ".nuxt",
    ".cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    "coverage",
    "out",
    "output",
    "outputs",
    "artifacts",
    "generated",
    "vendor",
    "target",
    "logs",
    "secrets",
    "credentials",
    "htmlcov",
    "site-packages",
}
SECRET = re.compile(
    r"-----BEGIN [^\n]*PRIVATE KEY|"
    r"\b\w*(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|credential)['\x22]?\s*[:=]\s*\S",
    re.I,
)
BINARY = re.compile(rb"[\x00-\x08\x0b\x0e-\x1f\x7f]")


def read_text(path: Path):
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        return None
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or BINARY.search(data):
        return None
    return data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def sources(root: Path, paths=None):
    pending = [(root, [])]
    visited = total = 0
    while pending:
        folder, rules = pending.pop()
        try:
            ignore = folder / ".gitignore"
            try:
                ignore.lstat()
            except FileNotFoundError:
                pass
            else:
                patterns = read_text(target_path(root, ignore.relative_to(root).as_posix()))
                if patterns is None:
                    continue
                rules = [*rules, (folder, GitIgnoreSpec.from_lines(patterns.splitlines()))]
            entries = folder.iterdir()
            for entry in entries:
                visited += 1
                if visited > 50000:
                    raise ValueError("Workspace exceeds the 50000 entry scan limit")
                name = entry.name.lower()
                if (
                    not allowed(name)
                    or name in EXCLUDED
                    or name.startswith((".venv", ".env", "credentials.", "secrets.", "secret."))
                ):
                    continue
                relative = entry.relative_to(root).as_posix()
                try:
                    path = target_path(root, relative)
                    directory = path.is_dir()
                    if any(
                        spec.match_file(path.relative_to(base).as_posix() + ("/" if directory else ""))
                        for base, spec in rules
                    ):
                        continue
                    if paths is not None and relative not in paths and not (directory and any(p.startswith(relative + "/") for p in paths)):
                        continue
                    if directory:
                        pending.append((path, rules))
                        continue
                    if path.suffix.lower() not in SUFFIXES or ".min." in name or ".generated." in name:
                        continue
                    content = read_text(path)
                    if not content or SECRET.search(content) or redact_sensitive_text(content) != content:
                        continue
                    if redact_sensitive_text(relative) != relative:
                        continue
                    total += len(content.encode())
                    if total > 50_000_000:
                        raise ValueError("Workspace exceeds the 50 MB source limit")
                    yield relative, content
                except (OSError, UnicodeError, SafeAPIError):
                    continue
        except (OSError, UnicodeError, SafeAPIError):
            continue
