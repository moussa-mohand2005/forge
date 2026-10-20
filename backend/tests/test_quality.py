from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
import app.quality as quality
import app.sandbox as sandbox


def set_test_root(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)


def test_quality_scan_reports_python_syntax_errors(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "broken.py").write_text("def broken(:\n    pass\n", encoding="utf-8")

    response = TestClient(app).post(
        "/api/quality/scan",
        json={"workspace_path": "project"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "completed"
    assert payload["files_scanned"] == 1
    assert payload["findings"][0]["category"] == "syntax"
    assert payload["findings"][0]["severity"] == "high"


def test_quality_scan_reports_dangerous_python_calls(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "unsafe.py").write_text("value = eval(user_input)\n", encoding="utf-8")

    response = TestClient(app).post(
        "/api/quality/scan",
        json={"workspace_path": "project"},
    )

    assert response.status_code == 200
    findings = response.json()["findings"]
    assert any(item["category"] == "security" and item["severity"] == "high" for item in findings)


def test_quality_scan_reports_hardcoded_secret_like_assignments(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "config.py").write_text(
        'API_KEY = "live-secret-value-123456789"\n',
        encoding="utf-8",
    )

    response = TestClient(app).post(
        "/api/quality/scan",
        json={"workspace_path": "project"},
    )

    assert response.status_code == 200
    findings = response.json()["findings"]
    assert any(item["category"] == "security" and "secret" in item["title"].lower() for item in findings)


def test_quality_scan_ignores_secret_placeholders(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "config.py").write_text(
        'API_KEY = "your-api-key-placeholder"\n',
        encoding="utf-8",
    )

    response = TestClient(app).post(
        "/api/quality/scan",
        json={"workspace_path": "project"},
    )

    assert response.status_code == 200
    assert not any(item["category"] == "security" for item in response.json()["findings"])


def test_quality_scan_is_available_as_read_only_tool(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    (tmp_path / "clean.py").write_text("print('ok')\n", encoding="utf-8")

    response = TestClient(app).post(
        "/api/tools/call",
        json={"name": "quality.scan", "payload": {"workspace_path": "."}},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "quality.scan"
    assert response.json()["permission"] == "read"
    assert response.json()["result"]["mutating"] is False
