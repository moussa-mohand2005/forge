"""Bounded, read-only source structure extraction."""

from __future__ import annotations

import ast
import re
from typing import Literal

from pydantic import BaseModel, Field


SymbolKind = Literal["import", "function", "class", "endpoint"]


class ProjectSymbol(BaseModel):
    kind: SymbolKind
    name: str = Field(min_length=1, max_length=300)
    line: int = Field(ge=1)
    end_line: int = Field(ge=1)


class StructureExtraction(BaseModel):
    symbols: list[ProjectSymbol] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    truncated: bool = False


def _bounded(symbols: list[ProjectSymbol], max_symbols: int) -> StructureExtraction:
    limit = max(1, min(max_symbols, 500))
    return StructureExtraction(symbols=symbols[:limit], truncated=len(symbols) > limit)


def _python_symbols(path: str, content: str, max_symbols: int) -> StructureExtraction:
    try:
        tree = ast.parse(content, filename=path)
    except (SyntaxError, ValueError, TypeError):
        return StructureExtraction(warnings=[f"{path}: python_parse_error"])

    symbols: list[ProjectSymbol] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                symbols.append(ProjectSymbol(kind="import", name=item.name, line=node.lineno, end_line=node.lineno))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            for item in node.names:
                name = f"{module}.{item.name}" if module else item.name
                symbols.append(ProjectSymbol(kind="import", name=name, line=node.lineno, end_line=node.lineno))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end_line = getattr(node, "end_lineno", node.lineno)
            symbols.append(ProjectSymbol(kind="function", name=node.name, line=node.lineno, end_line=end_line))
            for decorator in node.decorator_list:
                if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute):
                    if isinstance(decorator.func.value, ast.Name) and decorator.func.value.id in {"app", "router"}:
                        if decorator.args and isinstance(decorator.args[0], ast.Constant) and isinstance(decorator.args[0].value, str):
                            symbols.append(ProjectSymbol(kind="endpoint", name=f"{decorator.func.attr.upper()} {decorator.args[0].value}", line=decorator.lineno, end_line=decorator.lineno))
        elif isinstance(node, ast.ClassDef):
            end_line = getattr(node, "end_lineno", node.lineno)
            symbols.append(ProjectSymbol(kind="class", name=node.name, line=node.lineno, end_line=end_line))
    symbols.sort(key=lambda item: (item.line, item.kind, item.name))
    return _bounded(symbols, max_symbols)


_IMPORT_RE = re.compile(r"^\s*(?:import\s+([^;]+)|(?:export\s+)?(?:const|let|var)\s+\w+\s*=\s*require\(['\"]([^'\"]+)|(?:import|export)\s+.*?\s+from\s+['\"]([^'\"]+))")
_FUNCTION_RE = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)|^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\(")
_CLASS_RE = re.compile(r"^\s*(?:export\s+)?class\s+([A-Za-z_$][\w$]*)")
_ENDPOINT_RE = re.compile(r"\b(?:app|router)\.(get|post|put|patch|delete|options|head)\s*\(\s*['\"]([^'\"]+)")


def _javascript_symbols(path: str, content: str, max_symbols: int) -> StructureExtraction:
    symbols: list[ProjectSymbol] = []
    warnings: list[str] = []
    for line_number, line in enumerate(content.splitlines(), start=1):
        if len(line) > 12_000:
            warnings.append(f"{path}: minified_or_long_line")
            continue
        match = _IMPORT_RE.search(line)
        if match:
            imported = next((value for value in match.groups() if value), "unknown")
            symbols.append(ProjectSymbol(kind="import", name=imported.strip(), line=line_number, end_line=line_number))
        match = _FUNCTION_RE.search(line)
        if match:
            symbols.append(ProjectSymbol(kind="function", name=next(value for value in match.groups() if value), line=line_number, end_line=line_number))
        match = _CLASS_RE.search(line)
        if match:
            symbols.append(ProjectSymbol(kind="class", name=match.group(1), line=line_number, end_line=line_number))
        match = _ENDPOINT_RE.search(line)
        if match:
            symbols.append(ProjectSymbol(kind="endpoint", name=f"{match.group(1).upper()} {match.group(2)}", line=line_number, end_line=line_number))
    bounded = _bounded(symbols, max_symbols)
    bounded.warnings = warnings[:100]
    return bounded


def extract_structure(path: str, language: str, content: str, max_symbols: int = 100) -> StructureExtraction:
    if language.lower() == "python" or path.lower().endswith(".py"):
        return _python_symbols(path, content, max_symbols)
    if language.lower() in {"javascript", "typescript"} or path.lower().endswith((".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx")):
        return _javascript_symbols(path, content, max_symbols)
    return StructureExtraction()
