from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
import app.project_manifest as project_manifest
import app.sandbox as sandbox


def test_manifest_reports_languages_configs_and_tests(tmp_path: Path, monkeypatch):
    project = tmp_path / "sample"
    (project / "src").mkdir(parents=True)
    (project / "tests").mkdir()
    (project / "node_modules" / "ignored").mkdir(parents=True)
    (project / "src" / "app.ts").write_text("export const app = true;\n", encoding="utf-8")
    (project / "tests" / "app.test.ts").write_text("it('works', () => {});\n", encoding="utf-8")
    (project / "package.json").write_text("{}", encoding="utf-8")
    (project / ".env").write_text("SECRET=value", encoding="utf-8")
    (project / "node_modules" / "ignored" / "index.js").write_text("ignored", encoding="utf-8")

    monkeypatch.setattr(project_manifest, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    response = TestClient(app).post("/api/project/manifest", json={"workspace_path": "sample"})

    assert response.status_code == 200
    body = response.json()
    assert body["files_scanned"] == 3
    assert body["languages"] == {"JSON": 1, "TypeScript": 2}
    assert body["test_files"] == ["tests/app.test.ts"]
    assert body["config_files"] == ["package.json"]
    assert ".env" not in [item["path"] for item in body["files"]]
    assert all("node_modules" not in item["path"] for item in body["files"])


def test_manifest_rejects_workspace_escape(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(project_manifest, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    response = TestClient(app).post("/api/project/manifest", json={"workspace_path": ".."})

    assert response.status_code == 422


def test_manifest_detects_framework_dependencies_and_symbols(tmp_path: Path, monkeypatch):
    project = tmp_path / "sample"
    (project / "src").mkdir(parents=True)
    (project / "package.json").write_text('{"dependencies":{"react":"^19.0.0","fastify":"4.0.0"}}', encoding="utf-8")
    (project / "src" / "api.ts").write_text("import Fastify from 'fastify';\nexport function start() {}\n", encoding="utf-8")
    monkeypatch.setattr(project_manifest, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)

    result = project_manifest.build_manifest(project_manifest.ProjectManifestRequest(workspace_path="sample"))

    assert {item.name for item in result.frameworks} >= {"React", "Fastify"}
    assert {item.name for item in result.dependencies} >= {"react", "fastify"}
    api_file = next(item for item in result.files if item.path == "src/api.ts")
    assert any(symbol.name == "start" and symbol.line == 2 for symbol in api_file.symbols)


def test_manifest_warns_and_continues_on_malformed_inputs(tmp_path: Path, monkeypatch):
    project = tmp_path / "sample"
    project.mkdir()
    (project / "package.json").write_text("{broken", encoding="utf-8")
    (project / "broken.py").write_text("def broken(:", encoding="utf-8")
    monkeypatch.setattr(project_manifest, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)

    result = project_manifest.build_manifest(project_manifest.ProjectManifestRequest(workspace_path="sample"))

    assert result.files_scanned == 2
    assert len(result.warnings) == 2
