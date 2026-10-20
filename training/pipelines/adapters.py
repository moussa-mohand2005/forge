"""Explicit task contracts; targets are never inserted in source context."""
import json
import re
import ast
from training.cleaning import clean_documentation, clean_repair

SOURCES = ('codesearchnet-python', 'codesearchnet-javascript', 'swe-gym',
           'codereviewer-comment-generation', 'codereviewer-code-refinement',
           'codereviewer-quality', 'cvefixes', 'methods2test', 'nl2bash')


def required(row, name):
    value = row.get(name)
    if not isinstance(value, str) or not value.strip(): raise ValueError('missing_' + name)
    return value.replace('\r\n', '\n').strip()


def normalize_repository(value):
    if not isinstance(value, str):
        return value
    value = value.strip()
    match = re.search(r'https?://[^\s)\]]+', value)
    return match.group(0).rstrip('\\') if match else value


def javascript_without_comments(code):
    import tree_sitter_javascript
    from tree_sitter import Language, Parser
    parser = Parser(Language(tree_sitter_javascript.language()))
    raw = code.encode('utf-8')
    tree = parser.parse(raw)
    if tree.root_node.has_error: raise ValueError('javascript_syntax')
    spans, stack = [], [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type == 'comment': spans.append((node.start_byte, node.end_byte))
        else: stack.extend(node.children)
    for start, end in sorted(spans, reverse=True): raw = raw[:start] + b' ' + raw[end:]
    return raw.decode('utf-8')


def cve_description(value):
    """Return the English CVE description from SQLite's serialized value."""
    parsed = value
    if isinstance(value, str):
        try:
            parsed = ast.literal_eval(value)
        except (SyntaxError, ValueError):
            parsed = value
    if isinstance(parsed, list):
        entries = [item for item in parsed if isinstance(item, dict) and isinstance(item.get('value'), str)]
        english = next((item['value'] for item in entries if item.get('lang') == 'en'), None)
        return english or (entries[0]['value'] if entries else '')
    return parsed if isinstance(parsed, str) else ''


def strip_license_header(code):
    """Remove only a leading comment block that declares copyright or a license."""
    pattern = re.compile(r'\A\s*(?:(?:/\*[\s\S]*?\*/)|(?://[^\n]*\n)|(?:#[^\n]*\n)|(?:--[^\n]*\n))\s*')
    match = pattern.match(code)
    if not match:
        return code
    header = match.group(0)
    markers = ('copyright', 'license', 'spdx', 'apache', 'mit license', 'gnu general public')
    if not any(marker in header.lower() for marker in markers):
        return code
    return code[match.end():]


def is_test_file(path):
    normalized = (path or '').replace('\\', '/').lower()
    parts = normalized.split('/')
    filename = parts[-1] if parts else ''
    return any(part in {'test', 'tests'} for part in parts) or filename.endswith(('test.java', 'tests.java', '_test.py', 'test.py'))


def adapt(source, row):
    if '_error' in row: raise ValueError(row['_error'])
    metadata = {'execution_verified': False}
    repo = normalize_repository(row.get('repo') or row.get('repository_name') or row.get('repo_url'))
    if source.startswith('codesearchnet'):
        code, target = required(row, 'func_code_string'), required(row, 'func_documentation_string')
        if source.endswith('python'):
            result = clean_documentation(code, target)
            if result is None: raise ValueError('python_documentation_quality')
            prompt = result['messages'][1]['content']
        else:
            code = javascript_without_comments(code)
            if target in code: raise ValueError('target_in_input')
            prompt = 'Document this JavaScript function. Return only documentation text.\n' + code
        agent, task = 'documentation', 'documentation'
        metadata['url'] = row.get('func_code_url')
    elif source == 'swe-gym':
        result = clean_repair(required(row, 'problem_statement'), required(row, 'patch'))
        if result is None: raise ValueError('repair_quality')
        prompt, target = [m['content'] for m in result['messages'][1:]]
        agent, task = 'debugging', 'patch_generation'
        metadata.update(commit=row.get('base_commit'), instance_id=row.get('instance_id'), context='partial pre-fix excerpts')
    elif source == 'codereviewer-comment-generation':
        prompt = 'Review this proposed change. Return a review comment.\nOriginal file:\n' + required(row, 'oldf') + '\nDiff:\n' + required(row, 'patch')
        target = required(row, 'msg')
        if re.fullmatch(r'(?i)(lgtm[.!]?|thanks[.!]?|:+1:|approved)', target): raise ValueError('nontechnical_review')
        agent, task = 'code-review', 'review_comment'
    elif source == 'codereviewer-code-refinement':
        prompt = 'Revise this code excerpt using the review. Return the revised diff excerpt in the source format.\nCode:\n' + required(row, 'old') + '\nReview:\n' + required(row, 'comment')
        target = required(row, 'new')
        agent, task = 'code-review', 'refinement_excerpt'
    elif source == 'codereviewer-quality':
        if type(row.get('y')) is not int or row['y'] not in (0, 1): raise ValueError('invalid_quality_label')
        prompt = 'Predict the source dataset review label (0 or 1) for this change. This is not a bug or security verdict.\n' + required(row, 'patch')
        target = str(row['y'])
        repo = repo or row.get('proj')
        agent, task = 'code-review', 'review_quality_label'
    elif source == 'methods2test':
        repo = row.get('repository', {}).get('url')
        method = required(row.get('focal_method', {}), 'body')
        target = required(row.get('test_case', {}), 'body')
        if '@Test' not in target: raise ValueError('missing_junit_annotation')
        context = {k: row.get('focal_class', {}).get(k) for k in ('identifier', 'fields', 'superclass', 'interfaces')}
        prompt = 'Generate a Java/JUnit test for this method. Context may be incomplete.\nClass context:\n' + json.dumps(context, ensure_ascii=False) + '\nMethod:\n' + method
        agent, task = 'test-generation', 'java_junit'
        metadata['context'] = 'partial; imports and fixtures require executable validation'
    elif source == 'cvefixes':
        if is_test_file(row.get('old_path')): raise ValueError('test_file_excluded')
        code = strip_license_header(required(row, 'code_before'))
        target = required({'description': cve_description(row.get('description'))}, 'description')
        prompt = 'Explain the recorded vulnerability associated with this pre-fix file. File-level association is not proof that every function is vulnerable.\n' + code
        agent, task = 'code-analysis', 'recorded_vulnerability_explanation'
        metadata.update(cve_id=row.get('cve_id'), commit=row.get('hash'), file=row.get('old_path'),
                       language=row.get('programming_language'), method_id=row.get('method_change_id'),
                       method_name=row.get('method_name'), method_signature=row.get('method_signature'),
                       start_line=row.get('start_line'), end_line=row.get('end_line'),
                       source_token_count=row.get('token_count'))
    elif source == 'nl2bash':
        prompt = 'Return a Bash command for this request.\n' + required(row, 'instruction')
        target = required(row, 'command')
        # Conservative quarantine, not a security guarantee or authorization to execute.
        if re.search(r'\b(rm|sudo|su|dd|mkfs|shred|reboot|shutdown|eval|exec|curl|wget)\b|[><`]|\$\(|-delete\b', target):
            raise ValueError('command_requires_safety_review')
        repo = 'TellinaTool/nl2bash'
        agent, task = 'devops', 'bash_command'
        metadata['safety'] = 'heuristic_screen_only; never_execute_automatically'
    else: raise ValueError('unsupported_source')
    if not isinstance(repo, str) or not repo.strip(): raise ValueError('missing_repository_provenance')
    if not prompt.strip() or not target.strip(): raise ValueError('empty_content')
    return {'agent': agent, 'task': task, 'repo': repo, 'input': prompt, 'target': target, 'metadata': metadata}
