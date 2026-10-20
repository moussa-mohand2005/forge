"""Resolve static Python imports against supplied project paths, never execute code."""
import ast
from pathlib import PurePosixPath


def python_dependencies(selected: str, content: str, available: set[str], warnings: list[str]) -> set[str]:
    if PurePosixPath(selected).suffix != '.py':
        return set()
    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError, RecursionError):
        warnings.append(f'{selected}: Python imports unavailable (invalid or unsupported syntax)')
        return set()
    parent = PurePosixPath(selected).parent
    current = parent
    known = available | {selected}
    while str(current / '__init__.py') in known and str(current) != '.':
        current = current.parent
    roots = [str(current) if str(current) != '.' else '']
    if selected.startswith('src/'):
        roots.append('src')
    roots.extend(['', 'src'])
    roots.extend(str(PurePosixPath(path).parent) for path in sorted(available)
                 if PurePosixPath(path).name == 'pyproject.toml')
    roots = list(dict.fromkeys('' if root == '.' else root for root in roots))

    def find(base: str) -> set[str]:
        choices = [base + '/__init__.py', base + '.py']
        target = next((path for path in choices if path in available), None)
        if target is None:
            return set()
        result = {target}
        for ancestor in PurePosixPath(target).parents:
            initializer = str(ancestor / '__init__.py')
            if initializer in available:
                result.add(initializer)
        return result

    def join(root: str, module: str) -> str:
        return '/'.join(part for part in (root, module.replace('.', '/')) if part)

    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                for root in roots:
                    matches = find(join(root, alias.name))
                    if matches:
                        found.update(matches)
                        break
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = list(parent.parts) if str(parent) != '.' else []
                if node.level - 1 > len(parts):
                    warnings.append(f'{selected}: relative Python import outside project')
                    continue
                base_parts = parts[:len(parts) - node.level + 1]
                bases = [join('/'.join(base_parts), node.module or '')]
            else:
                bases = [join(root, node.module or '') for root in roots]
            for base in bases:
                matches = find(base) if base else set()
                for alias in node.names:
                    if alias.name != '*':
                        matches.update(find('/'.join(part for part in (base, alias.name) if part)))
                if matches:
                    found.update(matches)
                    break
    return found - {selected}
