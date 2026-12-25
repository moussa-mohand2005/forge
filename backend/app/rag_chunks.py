"""Split UTF-8 source without discarding imports, comments or test bodies."""

import re
from dataclasses import dataclass
from hashlib import sha256

import tree_sitter_javascript as javascript
import tree_sitter_python as python
import tree_sitter_typescript as typescript
from tree_sitter import Language, Parser

GRAMMARS = {
    ".py": python.language,
    ".ts": typescript.language_typescript,
    ".tsx": typescript.language_tsx,
    **dict.fromkeys((".js", ".jsx", ".mjs", ".cjs"), javascript.language),
}
DECLARATIONS = {
    "function_definition",
    "class_definition",
    "function_declaration",
    "generator_function_declaration",
    "class_declaration",
    "method_definition",
    "abstract_class_declaration",
    "interface_declaration",
}
MAX_CHUNK_BYTES = 480


@dataclass(frozen=True)
class Chunk:
    symbol: str
    start_line: int
    end_line: int
    content: str

    @property
    def digest(self):
        return sha256(self.content.encode()).hexdigest()


def code_boundaries(source, grammar):
    tree = Parser(Language(grammar())).parse(source)
    stack = [(tree.root_node, "")]
    while stack:
        node, scope = stack.pop()
        value = node.child_by_field_name("value")
        if node.type in DECLARATIONS or (
            node.type in {"variable_declarator", "public_field_definition", "field_definition", "pair"}
            and value
            and value.type in {"arrow_function", "function_expression", "class"}
        ):
            name = (
                node.child_by_field_name("name")
                or node.child_by_field_name("key")
                or node.child_by_field_name("property")
            )
            if name:
                label = source[name.start_byte : name.end_byte].decode()
                parent = node
                while parent.parent and parent.parent.type in {
                    "decorated_definition",
                    "export_statement",
                    "lexical_declaration",
                    "variable_declaration",
                }:
                    parent = parent.parent
                yield parent.start_byte, parent.end_byte, scope, label
                scope = f"{scope}.{label}" if scope else label
        stack.extend((child, scope) for child in reversed(node.named_children))


def markdown_boundaries(source):
    fence = None
    offset = 0
    previous = None
    for line in source.split(b"\n"):
        text = line.decode().rstrip()
        if fence:
            if re.fullmatch(r" {0,3}" + re.escape(fence[0]) + "{%d,}" % len(fence), text):
                fence = None
        elif match := re.match(r" {0,3}(\x60{3,}|~{3,})", text):
            fence = match[1]
        elif match := re.match(r" {0,3}#{1,6}\s+(.+)", text):
            yield offset, match[1]
        elif previous and re.fullmatch(r" {0,3}(?:=+|-+)", text):
            yield previous
        previous = (offset, text.strip()) if text.strip() and not fence else None
        offset += len(line) + 1


def chunks(text: str, suffix: str):
    source = text.encode()
    marks = {0: "", len(source): ""}
    if suffix in GRAMMARS:
        for start, end, scope, label in code_boundaries(source, GRAMMARS[suffix]):
            marks[start] = f"{scope}.{label}" if scope else label
            marks.setdefault(end, scope)
    elif suffix in {".md", ".markdown"}:
        marks.update(markdown_boundaries(source))

    line = 1
    offsets = sorted(marks)
    for start, end in zip(offsets, offsets[1:]):
        symbol = marks[start][:512]
        while start < end:
            stop = min(start + MAX_CHUNK_BYTES, end)
            if stop < end:
                newline = source.rfind(b"\n", start, stop)
                if newline >= start:
                    stop = newline + 1
                else:
                    while source[stop] & 0xC0 == 0x80:
                        stop -= 1
            part = source[start:stop].decode()
            next_line = line + part.count("\n")
            if part.strip():
                yield Chunk(symbol, line, next_line - int(part.endswith("\n")), part)
            line = next_line
            start = stop
