from app.context_selection import ContextCandidate, ContextSelectionRequest, select_context
import pytest
from pydantic import ValidationError


def test_compact_context_prefers_import_then_test_then_config():
    request = ContextSelectionRequest(
        selected_file="src/service.ts",
        selected_content="import { parse } from './parse';\nexport const run = parse;",
        mode="compact",
        candidates=[
            ContextCandidate(path="vite.config.ts", content="export default {}", kind="config"),
            ContextCandidate(path="src/service.test.ts", content="test('run', () => {})", kind="test"),
            ContextCandidate(path="src/parse.ts", content="export function parse() {}", kind="source"),
        ],
    )
    result = select_context(request)
    assert [item.reason for item in result.items] == ["local_import", "related_test", "project_config"]
    assert all(item.start_line >= 1 and item.end_line >= item.start_line for item in result.items)


def test_long_single_line_candidate_is_bounded():
    candidate = ContextCandidate(path="src/generated.ts", content="x" * 100_000, kind="source")
    result = select_context(ContextSelectionRequest(selected_file="src/app.ts", selected_content="", candidates=[candidate], mode="full"))
    assert sum(len(item.content) for item in result.items) <= 100_000
    assert result.warnings == ["src/generated.ts: minified_or_long_line"]


def test_context_selection_is_deterministic():
    candidates = [ContextCandidate(path="src/b.ts", content="export const b = 1;", kind="source"), ContextCandidate(path="src/a.ts", content="export const a = 1;", kind="source")]
    request = ContextSelectionRequest(selected_file="src/app.ts", selected_content="", candidates=candidates, mode="full")
    assert select_context(request).model_dump() == select_context(request).model_dump()


@pytest.mark.parametrize('source,code,dependencies', [
    ('app/main.py', 'import app.helpers as h', ['app/helpers.py', 'app/__init__.py']),
    ('app/main.py', 'from .helpers import calculate', ['app/helpers.py']),
    ('app/main.py', 'from . import helpers', ['app/helpers.py']),
    ('app/sub/main.py', 'from .. import helpers', ['app/helpers.py']),
    ('src/pkg/main.py', 'from pkg import helpers', ['src/pkg/__init__.py', 'src/pkg/helpers.py']),
    ('src/pkg/main.py', 'from pkg.helpers import calculate as c', ['src/pkg/__init__.py', 'src/pkg/helpers.py']),
])
def test_python_static_imports_rank_dependencies_ahead_of_tests(source, code, dependencies):
    candidates = [ContextCandidate(path=path, content='value = 1') for path in dependencies]
    candidates.append(ContextCandidate(path='tests/test_main.py', content='assert True', kind='test'))
    result = select_context(ContextSelectionRequest(selected_file=source, selected_content=code, candidates=candidates))
    imported = {item.path for item in result.items if item.reason == 'local_import'}
    assert imported == set(dependencies)
    assert result.items[0].reason == 'local_import'


def test_alias_and_transitive_provenance_survive_backend_ranking():
    request = ContextSelectionRequest(selected_file='src/main.ts', selected_content="import { foo } from '@/foo';", candidates=[
        ContextCandidate(path='src/foo.ts', content='export const foo = 1', imported_by=['src/main.ts']),
        ContextCandidate(path='src/deep.ts', content='export const deep = 2', imported_by=['src/foo.ts']),
        ContextCandidate(path='tests/main.test.ts', content='test()', kind='test'),
        ContextCandidate(path='src/unrelated.ts', content='unrelated', imported_by=['src/not-selected.ts']),
    ])
    result = select_context(request)
    reasons = {item.path: item.reason for item in result.items}
    assert reasons['src/foo.ts'] == reasons['src/deep.ts'] == 'local_import'
    assert reasons['src/unrelated.ts'] == 'nearby_source'


def test_direct_dependency_ranks_before_alphabetically_earlier_transitive_file():
    result = select_context(ContextSelectionRequest(selected_file='src/main.ts', candidates=[
        ContextCandidate(path='src/z-direct.ts', content='direct', imported_by=['src/main.ts']),
        ContextCandidate(path='src/a-transitive.ts', content='transitive', imported_by=['src/z-direct.ts']),
    ]))
    assert [item.path for item in result.items] == ['src/z-direct.ts', 'src/a-transitive.ts']


def test_importer_path_length_is_bounded_like_candidate_paths():
    with pytest.raises(ValidationError):
        ContextCandidate(path='main.py', content='value', imported_by=['a'*1001 + '.py'])


def test_js_directory_index_and_runtime_extension_resolve_for_ranking():
    result = select_context(ContextSelectionRequest(selected_file='src/main.ts',
        selected_content="import './utils'; import './helper.js';", candidates=[
            ContextCandidate(path='src/utils/index.ts', content='export const x = 1'),
            ContextCandidate(path='src/helper.ts', content='export const y = 1'),
        ]))
    assert [item.reason for item in result.items] == ['local_import', 'local_import']


@pytest.mark.parametrize('path', ['../secret.py', '/etc/passwd', 'C:/secret.ts', '.env', '.aws/credentials', 'src/private.p12', '.git/config'])
def test_context_selection_rejects_unsafe_candidate_paths(path):
    with pytest.raises(ValidationError):
        ContextCandidate(path=path, content='secret')


def test_context_selection_rejects_unsafe_selected_and_importer_paths():
    with pytest.raises(ValidationError):
        ContextSelectionRequest(selected_file='../main.py')
    with pytest.raises(ValidationError):
        ContextCandidate(path='src/foo.ts', content='value', imported_by=['../outside.ts'])


def test_python_comment_and_string_do_not_become_imports():
    result = select_context(ContextSelectionRequest(selected_file='main.py',
        selected_content='# import private\ntext = "import private"',
        candidates=[ContextCandidate(path='private.py', content='value = 1')]))
    assert result.items[0].reason == 'nearby_source'


def test_javascript_looking_import_inside_python_string_is_not_a_dependency():
    result = select_context(ContextSelectionRequest(selected_file='main.py',
        selected_content='text = "import \'./private\'"',
        candidates=[ContextCandidate(path='private.py', content='value = 1')]))
    assert result.items[0].reason == 'nearby_source'


def test_partial_candidate_is_disclosed_and_size_bounds_remain_enforced():
    request = ContextSelectionRequest(selected_file='main.py', mode='compact', candidates=[
        ContextCandidate(path=f'file{i}.py', content=('x'*5999+'\n')*4)
        for i in range(6)
    ])
    result = select_context(request)
    assert sum(len(item.content) for item in result.items) <= 60000
    assert len(result.items) <= 6
    partial = [path for path in {item.path for item in result.items}
               if max(item.end_line for item in result.items if item.path == path) < 4]
    assert partial
    assert all(any(path in notice for notice in result.warnings + result.omitted) for path in partial)
