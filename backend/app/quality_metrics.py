"""Read-only Python metrics and conservative exact-line duplication estimates.

Source is parsed, never imported. Ruff receives stdin with --isolated so scanned
repositories cannot supply executable plugins or configuration. No auto-fixes.
"""

from __future__ import annotations

import ast
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import subprocess
import sys

MAX_DUPLICATION_WINDOWS = 100_000
MAX_REPORTED_GROUPS = 100


def _typescript_metrics(sources: dict[str, str], *, generated_test: bool = False) -> dict:
    if not sources:
        return {"version": None, "files": {}}
    script = Path(__file__).with_name("typescript_quality.cjs")
    try:
        command = ["node", str(script)]
        if generated_test:
            command.append("--generated-test")
        result = subprocess.run(command, input=json.dumps(sources), text=True,
                                encoding="utf-8", capture_output=True, timeout=30)
        if result.returncode != 0:
            return {"version": None, "files": {}, "error": "Node/TypeScript compiler unavailable or failed"}
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"version": None, "files": {}, "error": "Node/TypeScript metrics unavailable or timed out"}


def check_generated_typescript(path: str, source: str) -> dict | None:
    """Check syntax and normalize the selected source import for a sibling test."""
    return _typescript_metrics({path: source}, generated_test=True).get("files", {}).get(path)


def _tool_version(name: str) -> dict:
    try:
        return {"status": "available", "version": version(name)}
    except PackageNotFoundError:
        return {"status": "unavailable", "version": None}


def _duplication(sources: dict[str, str]) -> dict:
    """Six consecutive nonempty stripped physical lines; same-language only.

    Exact repeats across files or nonoverlapping occurrences within one file
    count. Overlapping windows for one occurrence are not clones by themselves.
    """
    windows: dict[tuple, list[tuple[str, tuple[int, ...]]]] = {}
    eligible = 0
    window_count = 0
    limited = False
    for path, source in sources.items():
        lines = [(i, line.strip()) for i, line in enumerate(source.splitlines(), 1) if line.strip()]
        eligible += len(lines)
        language = "python" if path.lower().endswith(".py") else "javascript-typescript"
        for start in range(len(lines) - 5):
            if window_count >= MAX_DUPLICATION_WINDOWS:
                limited = True
                break
            window = lines[start:start + 6]
            key = (language, tuple(line for _, line in window))
            windows.setdefault(key, []).append((path, tuple(i for i, _ in window)))
            window_count += 1
    duplicate_lines: set[tuple[str, int]] = set()
    groups = []
    for matches in windows.values():
        independent = len({path for path, _ in matches}) > 1 or (
            max(lines[0] for _, lines in matches) > min(lines[-1] for _, lines in matches)
        )
        if not independent:
            continue
        for path, lines in matches:
            duplicate_lines.update((path, line) for line in lines)
        if len(groups) < MAX_REPORTED_GROUPS:
            groups.append([{"path": path, "start_line": lines[0], "end_line": lines[-1]} for path, lines in matches[:100]])
    return {
        "method": "exact stripped nonempty-line windows; minimum 6 lines; same language family",
        "eligible_lines": eligible,
        "duplicate_lines": len(duplicate_lines),
        "percentage": round(100 * len(duplicate_lines) / eligible, 4) if eligible else 0.0,
        "groups": groups,
        "group_details_capped": len(groups) >= MAX_REPORTED_GROUPS or any(len(matches) > 100 for matches in windows.values()),
        "limited": limited,
        "windows_analyzed": window_count,
        "limitations": "Not semantic or token-normalized clones; comments count; no renamed-identifier detection.",
    }


def _standards(source: str, path: str) -> tuple[list | None, str | None]:
    try:
        result = subprocess.run(
            [sys.executable, "-m", "ruff", "check", "--isolated", "--no-cache",
             "--select", "E4,E7,E9,F", "--output-format", "json", "--stdin-filename", path, "-"],
            input=source, capture_output=True, text=True, encoding="utf-8", timeout=10,
        )
        if result.returncode not in (0, 1):
            return None, "Ruff execution failed"
        findings = json.loads(result.stdout)
        return [{"code": item["code"], "line": item["location"]["row"], "message": item["message"]} for item in findings], None
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return None, "Ruff unavailable, timed out or returned invalid output"


def _all_blocks(blocks):
    """Radon stores closures and inner classes separately from top-level blocks."""
    seen = set()
    pending = list(blocks)
    while pending:
        block = pending.pop(0)
        identity = (block.lineno, block.col_offset, block.name)
        if identity in seen:
            continue
        seen.add(identity)
        yield block
        pending.extend(getattr(block, "closures", []))
        pending.extend(getattr(block, "inner_classes", []))
        pending.extend(getattr(block, "methods", []))


def analyze_sources(sources: dict[str, str]) -> dict:
    """Analyze bounded source snapshots; unavailable results remain null."""
    tools = {name: _tool_version(name) for name in ("radon", "ruff")}
    js = _typescript_metrics({path: source for path, source in sources.items()
                             if Path(path).suffix.lower() in {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"}})
    tools["typescript"] = {"status": "available" if js.get("version") else "unavailable", "version": js.get("version")}
    records = []
    for path, source in sorted(sources.items()):
        item = {
            "path": path, "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
            "status": "unsupported_metrics", "complexity": None,
            "maintainability_index": None, "sloc": None, "standards": None, "errors": [],
        }
        if path.lower().endswith(".py"):
            try:
                ast.parse(source)
            except (SyntaxError, ValueError, RecursionError):
                item["status"] = "syntax_error"
                item["errors"].append("Python source could not be parsed")
            else:
                item["status"] = "measured"
                if tools["radon"]["status"] == "available":
                    from radon.complexity import cc_visit, cc_rank
                    from radon.metrics import mi_visit
                    from radon.raw import analyze

                    try:
                        item["complexity"] = [
                            {"name": block.name, "line": block.lineno,
                             "complexity": block.complexity, "rank": cc_rank(block.complexity)}
                            for block in _all_blocks(cc_visit(source))
                        ]
                        item["maintainability_index"] = round(mi_visit(source, multi=True), 4)
                        item["sloc"] = analyze(source).sloc
                    except (SyntaxError, ValueError, RecursionError, ZeroDivisionError):
                        item["errors"].append("Radon could not measure this source")
                else:
                    item["errors"].append("Radon not installed")
                item["standards"], error = _standards(source, path)
                if error:
                    item["errors"].append(error)
                if item["errors"]:
                    item["status"] = "partial"
        elif path in js["files"]:
            item.update(js["files"][path])
        elif Path(path).suffix.lower() in {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"}:
            item["status"] = "partial"
            item["errors"].append(js.get("error", "TypeScript metrics unavailable"))
        records.append(item)
    duplication = _duplication(sources)
    standards_measured = [item for item in records if item["standards"] is not None]
    complexity_measured = [item for item in records if item["complexity"] is not None]
    violations = sum(len(item["standards"]) for item in standards_measured) if standards_measured else None
    complex_blocks = sum(block["complexity"] > 10 for item in complexity_measured for block in item["complexity"]) if complexity_measured else None
    return {
        "tools": tools, "files": records, "duplication": duplication,
        "technical_debt_proxy": {
            "standards_violations": violations, "blocks_above_complexity_10": complex_blocks,
            "duplicate_lines": duplication["duplicate_lines"],
            "standards_measured_files": len(standards_measured),
            "complexity_measured_files": len(complexity_measured),
            "total_files": len(records),
            "measurement_incomplete": duplication["limited"] or any(item["status"] != "measured" for item in records),
            "remediation_hours": None,
            "definition": "Separate diagnostic counts, not a calibrated debt score or remediation-time estimate.",
        },
        "scope": {
            "python": "Radon cyclomatic complexity, SLOC and experimental maintainability index; Ruff E4,E7,E9,F",
            "javascript_typescript": "TypeScript compiler AST: function CC (if/loops/case/catch/ternary/&&/||/??), SLOC; explicit-any/loose-equality/var-declaration; experimental token-derived VS-style MI (not Radon-comparable)",
            "limitations": "Static indicators are not accuracy, functional correctness or proof of security. MI is experimental.",
        },
    }
