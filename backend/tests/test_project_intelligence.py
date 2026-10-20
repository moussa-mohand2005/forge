from app.project_intelligence import extract_structure


def test_extracts_python_symbols_with_one_based_lines():
    source = "from fastapi import FastAPI\napp = FastAPI()\n\n@app.get('/health')\ndef health():\n    return {}\n"
    result = extract_structure("app.py", "Python", source)
    assert [(item.kind, item.name, item.line) for item in result.symbols] == [
        ("import", "fastapi.FastAPI", 1),
        ("endpoint", "GET /health", 4),
        ("function", "health", 5),
    ]


def test_javascript_symbol_limit_is_fail_closed():
    source = "\n".join(f"export function f{i}() {{}}" for i in range(120))
    result = extract_structure("src/api.ts", "TypeScript", source, max_symbols=10)
    assert len(result.symbols) == 10
    assert result.truncated is True


def test_malformed_python_returns_bounded_warning():
    result = extract_structure("broken.py", "Python", "def broken(:")
    assert result.symbols == []
    assert result.warnings == ["broken.py: python_parse_error"]
