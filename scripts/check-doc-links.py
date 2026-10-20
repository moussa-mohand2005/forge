"""Validate repository Markdown links and prevent machine-local paths in docs."""

from __future__ import annotations

import re
import os
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse


IGNORED_DIRS = {
    ".git",
    ".venv",
    "node_modules",
    "dist",
    "coverage",
    "datasets",
    "runtime",
    "__pycache__",
}
MARKDOWN_LINK = re.compile(r"!?(?:\[[^\]]*\])\(([^)]+)\)")
MACHINE_PATH = re.compile(
    r"(?:[A-Za-z]:(?!//)[\\/]|\\\\[^\\/]+[\\/]+|(?<![\w/])/(?:Users|home)(?:/|$))"
)


def _markdown_files(root: Path) -> list[Path]:
    documents = []
    for directory, directories, files in os.walk(root, followlinks=False):
        directories[:] = [name for name in directories if name not in IGNORED_DIRS
                          and not name.startswith('.venv') and not (Path(directory) / name).is_symlink()]
        documents.extend(Path(directory) / name for name in files if name.endswith('.md'))
    return documents


def _is_external(target: str) -> bool:
    parsed = urlparse(target)
    return bool(parsed.scheme or target.startswith(("//", "mailto:")))


def check_documents(root: Path) -> list[str]:
    errors: list[str] = []
    root = root.resolve()
    for document in _markdown_files(root):
        try:
            text = document.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            errors.append(f"{document}: unreadable UTF-8 document: {error}")
            continue

        for line_number, line in enumerate(text.splitlines(), start=1):
            if MACHINE_PATH.search(line):
                errors.append(f"{document}:{line_number}: machine-local absolute path")
            for raw_target in MARKDOWN_LINK.findall(line):
                target = raw_target.strip().split(" ", 1)[0].strip("<>")
                if not target or target.startswith("#") or _is_external(target):
                    continue
                target_path = unquote(target.split("#", 1)[0])
                candidate = (document.parent / target_path).resolve()
                try:
                    candidate.relative_to(root)
                except ValueError:
                    errors.append(f"{document}:{line_number}: link escapes repository: {target}")
                    continue
                if not candidate.exists():
                    errors.append(f"{document}:{line_number}: missing relative link: {target}")
    return errors


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    errors = check_documents(root)
    if errors:
        print("Documentation integrity failed:")
        print("\n".join(errors))
        return 1
    print(f"Documentation integrity passed: {len(_markdown_files(root.resolve()))} Markdown files checked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
