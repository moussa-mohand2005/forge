"""Build a project-local static graph from the same sources as the chunk index."""

from collections import defaultdict
from pathlib import PurePosixPath
import posixpath
import re

import networkx as nx
from tree_sitter import Language, Parser

from app.rag_chunks import GRAMMARS, declaration_name

TEST_PATH = re.compile(r"(^|/)(__tests__|tests?|spec)/|(^|/)test_|(?:_test|\.test|\.spec)\.", re.I)
JS_EXT = [ext for ext in GRAMMARS if ext != ".py"]


def text(node):
    return node.text.decode() if node else ""


def field(node, key):
    return node.child_by_field_name(key)


def imports(node, python):
    """Yield module, local alias and exported name. Empty export means namespace."""
    if python:
        module = text(field(node, "module_name"))
        for item in node.children_by_field_name("name"):
            name = text(field(item, "name") or item)
            alias = text(field(item, "alias")) or name
            yield module or name, alias, name if module else ""
        if module and not node.children_by_field_name("name"):
            yield module, "", ""
        return
    module = text(field(node, "source"))[1:-1]
    yield module, "", ""
    for clause in node.named_children:
        if clause.type != "import_clause":
            continue
        for item in clause.named_children:
            if item.type == "identifier":
                yield module, text(item), "default"
            elif item.type == "namespace_import" and item.named_children:
                yield module, text(item.named_children[-1]), ""
            elif item.type == "named_imports":
                for spec in item.named_children:
                    name = text(field(spec, "name"))
                    yield module, text(field(spec, "alias")) or name, name


def module_paths(path, module):
    folder = posixpath.dirname(path)
    if path.endswith(".py"):
        dots = len(module) - len(module.lstrip("."))
        prefix = posixpath.join(folder, "../" * (dots - 1)) if dots else ""
        base = posixpath.normpath(posixpath.join(prefix, module[dots:].replace(".", "/")))
        return [base + ".py", posixpath.normpath(base + "/__init__.py")]
    if not module.startswith("."):
        return []
    base = posixpath.normpath(posixpath.join(folder, module))
    stem = base.removesuffix(".js")
    return [base] + [stem + ext for ext in JS_EXT] + [base + "/index" + ext for ext in JS_EXT]


def bases(node):
    parents = field(node, "superclasses")
    if parents:
        yield from parents.named_children
    for child in node.named_children:
        if child.type == "class_heritage":
            for expr in child.named_children:
                if expr.type == "extends_clause":
                    yield from expr.children_by_field_name("value")
                elif expr.type != "implements_clause":
                    yield expr


class GraphBuilder:
    def __init__(self):
        self.graph = nx.MultiDiGraph()
        self.files = {}
        self.symbols = defaultdict(list)
        self.bindings = defaultdict(set)
        self.references = []
        self.modules = set()

    def add_source(self, path, source):
        suffix = PurePosixPath(path).suffix.lower()
        root = (path, "", 1)
        self.files[path] = root
        testing = bool(TEST_PATH.search(path))
        self.graph.add_node(root, kind="test_file" if testing else "file")
        if suffix not in GRAMMARS:
            return
        tree = Parser(Language(GRAMMARS[suffix]())).parse(source.encode())
        stack = [(tree.root_node, root)]
        while stack:
            node, owner = stack.pop()
            line = node.start_point.row + 1
            if node.type in {"import_statement", "import_from_statement"}:
                for module, alias, exported in imports(node, suffix == ".py"):
                    self.modules.add((path, module, line))
                    if alias:
                        self.bindings[path, alias].add((module, exported))
                continue
            name = text(declaration_name(node))
            callee = ""
            if node.type in {"call", "call_expression", "new_expression"}:
                callee = text(field(node, "function") or field(node, "constructor"))
            elif node.type in {"jsx_opening_element", "jsx_self_closing_element"}:
                tag = text(field(node, "name"))
                if tag[:1].isupper():
                    callee = tag
            kind = "class" if "class" in node.type or node.type == "interface_declaration" else "function"
            if name.startswith("test_") and suffix == ".py":
                kind = "test"
            if testing and callee in {"it", "test", "it.only", "test.only"}:
                args = field(node, "arguments")
                title = text(args.named_children[0]) if args and args.named_children else ""
                name, kind, callee = title.strip("'\"\x60") or callee, "test", ""
            if name:
                qualified = ".".join(filter(None, (owner[1], name)))
                key = (path, qualified, line)
                self.graph.add_node(key, kind=kind)
                self.graph.add_edge(owner, key, key="DEFINES", resolved=True, line=line)
                self.symbols[path, qualified].append(key)
                if (
                    node.parent
                    and node.parent.type == "export_statement"
                    and any(child.type == "default" for child in node.parent.children)
                ):
                    self.symbols[path, "default"].append(key)
                owner = key
                if kind == "class":
                    for base in bases(node):
                        self.references.append((owner, text(base), "INHERITS", line))
            if callee:
                self.references.append((owner, callee[:256], "CALLS", line))
            stack.extend((child, owner) for child in reversed(node.named_children))

    def module(self, path, module):
        candidates = {p for p in module_paths(path, module) if p in self.files}
        return next(iter(candidates)) if len(candidates) == 1 else None

    def resolve(self, owner, name):
        path, scope, _ = owner
        if name.startswith(("self.", "this.")):
            while scope:
                enclosing = self.symbols.get((path, scope), [])
                if len(enclosing) == 1 and self.graph.nodes[enclosing[0]]["kind"] == "class":
                    member = scope + "." + name.split(".", 1)[1]
                    matches = self.symbols.get((path, member), [])
                    return matches[0] if len(matches) == 1 else None
                scope = scope.rpartition(".")[0]
            return None
        while True:
            matches = self.symbols.get((path, ".".join(filter(None, (scope, name)))))
            if matches:
                return matches[0] if len(matches) == 1 else None
            if not scope:
                break
            scope = scope.rpartition(".")[0]
        parts = name.split(".")
        for i in range(len(parts), 0, -1):
            binding = self.bindings.get((path, ".".join(parts[:i])))
            if not binding:
                continue
            if len(binding) != 1:
                return None
            module, exported = next(iter(binding))
            target = self.module(path, module)
            symbol = ".".join(filter(None, (exported, *parts[i:])))
            matches = self.symbols.get((target, symbol), [])
            return matches[0] if len(matches) == 1 else None
        return None

    def link(self, owner, target, name, relation, line):
        resolved = target is not None
        if not resolved:
            target = (owner[0], name, 0)
            self.graph.add_node(target, kind="unresolved")
        self.graph.add_edge(owner, target, key=relation, resolved=resolved, line=line)
        if relation == "CALLS" and self.graph.nodes[owner]["kind"] in {"test", "test_file"}:
            self.graph.add_edge(owner, target, key="TESTS", resolved=resolved, line=line)

    def finish(self):
        for path, module, line in sorted(self.modules):
            target = self.files.get(self.module(path, module))
            self.link(self.files[path], target, module, "IMPORTS", line)
        for owner, name, relation, line in self.references:
            self.link(owner, self.resolve(owner, name), name, relation, line)
        return self.graph
