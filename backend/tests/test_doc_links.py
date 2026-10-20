from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


_MODULE_SPEC = spec_from_file_location(
    "check_doc_links", Path(__file__).parents[2] / "scripts" / "check-doc-links.py"
)
assert _MODULE_SPEC and _MODULE_SPEC.loader
_MODULE = module_from_spec(_MODULE_SPEC)
_MODULE_SPEC.loader.exec_module(_MODULE)
check_documents = _MODULE.check_documents


def test_document_checker_accepts_web_links_and_existing_relative_links(tmp_path: Path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text(
        "[local](../README.md) [web](https://example.com)\n", encoding="utf-8"
    )
    (tmp_path / "README.md").write_text("# Project\n", encoding="utf-8")

    assert check_documents(tmp_path) == []


def test_document_checker_reports_missing_relative_links_and_machine_paths(tmp_path: Path):
    (tmp_path / "README.md").write_text(
        "[missing](docs/missing.md)\nC:/Users/example/project/file.py\n",
        encoding="utf-8",
    )

    errors = check_documents(tmp_path)

    assert any("missing.md" in error for error in errors)
    assert any("machine-local absolute path" in error for error in errors)


def test_document_checker_ignores_generated_and_dataset_directories(tmp_path: Path):
    ignored = tmp_path / "datasets" / "raw"
    ignored.mkdir(parents=True)
    (ignored / "bad.md").write_text("[missing](nowhere.md)\n", encoding="utf-8")

    assert check_documents(tmp_path) == []


def test_document_checker_accepts_api_paths_and_ignores_named_virtualenv(tmp_path: Path):
    (tmp_path / 'README.md').write_text('POST /api/workspace/conversations/1/chat\n', encoding='utf-8')
    generated = tmp_path / '.venv-pipelines'
    generated.mkdir()
    (generated / 'NOTICE.md').write_text('[vendor](missing.md)\n', encoding='utf-8')
    assert check_documents(tmp_path) == []
