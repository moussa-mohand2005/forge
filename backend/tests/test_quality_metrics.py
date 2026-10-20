from app.quality import QualityScanRequest, scan_quality
import app.quality_metrics as metrics
import app.sandbox as sandbox


def test_python_branch_metrics_and_unused_import_are_measured():
    report = metrics.analyze_sources({
        "branch.py": "import os\n\ndef choose(x):\n    if x > 0:\n        return x + 1\n    return 0\n",
    })
    item = report["files"][0]
    assert item["complexity"][0]["complexity"] == 2
    assert 0 <= item["maintainability_index"] <= 100
    assert any(f["code"] == "F401" and f["line"] == 1 for f in item["standards"])
    assert report["tools"]["radon"]["status"] == "available"


def test_syntax_and_unsupported_language_do_not_look_like_zero_complexity():
    report = metrics.analyze_sources({
        "broken.py": "def broken(:\n",
        "clean.ts": "export const answer = 42;\n",
        "ok.py": "answer = 42\n",
    })
    files = {item["path"]: item for item in report["files"]}
    assert files["broken.py"]["status"] == "syntax_error"
    assert files["broken.py"]["maintainability_index"] is None
    assert files["clean.ts"]["status"] == "measured"
    assert files["clean.ts"]["complexity"] == []
    assert files["ok.py"]["status"] == "measured"


def test_duplicate_windows_count_union_of_lines_not_repeated_overlaps():
    source = "\n".join(f"value_{i} = {i}" for i in range(8)) + "\n"
    report = metrics.analyze_sources({"a.py": source, "b.py": source, "other.ts": "const x = 1;\n"})
    duplication = report["duplication"]
    assert duplication["duplicate_lines"] == 16
    assert duplication["eligible_lines"] == 17
    assert round(duplication["percentage"], 2) == 94.12
    assert metrics.analyze_sources({"only.py": source})["duplication"]["duplicate_lines"] == 0


def test_scan_exposes_metrics_without_reading_dependency_or_link_targets(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    project = tmp_path / "project"
    project.mkdir()
    (project / "ok.py").write_text("answer = 42\n", encoding="utf-8")
    dependencies = project / ".venv-pipelines"
    dependencies.mkdir()
    (dependencies / "ignored.py").write_text("eval(untrusted)\n", encoding="utf-8")
    result = scan_quality(QualityScanRequest(workspace_path="project"))
    assert result.files_scanned == 1
    assert result.metrics["files"][0]["path"] == "ok.py"
    assert result.mutating is False


def test_duplication_budget_is_reported_instead_of_silent_complete_measurement(monkeypatch):
    monkeypatch.setattr(metrics, "MAX_DUPLICATION_WINDOWS", 1)
    source = "\n".join(f"value_{i} = {i}" for i in range(8))
    report = metrics.analyze_sources({"a.py": source, "b.py": source})
    assert report["duplication"]["limited"] is True
    assert report["technical_debt_proxy"]["measurement_incomplete"] is True


def test_file_limit_marks_all_measurements_as_subset(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("app.quality.MAX_FILES", 1)
    (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("b = 2\n", encoding="utf-8")
    report = scan_quality(QualityScanRequest(workspace_path="."))
    assert report.scan_limited is True
    assert report.metrics["technical_debt_proxy"]["measurement_incomplete"] is True


def test_unmeasured_aggregates_are_null_not_successful_zero():
    report = metrics.analyze_sources({"broken.py": "def broken(:\n"})
    assert report["technical_debt_proxy"]["standards_violations"] is None
    assert report["technical_debt_proxy"]["blocks_above_complexity_10"] is None


def test_nested_function_complexity_is_not_lost():
    source = "def outer():\n    def inner(x):\n" + "".join(
        f"        if x == {i}:\n            return {i}\n" for i in range(11)
    ) + "        return -1\n    return inner(1)\n"
    report = metrics.analyze_sources({"nested.PY": source})
    assert any(block["name"] == "inner" and block["complexity"] == 12
               for block in report["files"][0]["complexity"])
    assert report["technical_debt_proxy"]["blocks_above_complexity_10"] == 1


def test_scan_reports_directory_discovery_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)

    def denied_walk(path, *, followlinks, onerror):
        onerror(PermissionError(13, "denied", str(tmp_path / "private")))
        yield str(tmp_path), [], []

    monkeypatch.setattr("app.quality.os.walk", denied_walk)
    report = scan_quality(QualityScanRequest(workspace_path="."))
    assert report.skipped_files[0]["reason"] == "directory_unreadable"
    assert report.metrics["technical_debt_proxy"]["measurement_incomplete"] is True
