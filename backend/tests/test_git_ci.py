from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
import app.git_ci as git_ci
from app.git_ci import GitReviewContext, changed_lines_from_diff
import app.sandbox as sandbox


def set_test_root(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(git_ci, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)


def test_changed_lines_only_accepts_added_side_diff_locations():
    diff = """diff --git a/calc.py b/calc.py
--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,2 @@
 def total(price, tax):
-    return price + tax
+    return price - tax
diff --git a/other.py b/other.py
--- a/other.py
+++ b/other.py
@@ -10,2 +10,3 @@
 keep()
+added()
 end()
"""
    assert changed_lines_from_diff(diff) == {"calc.py": [2], "other.py": [11]}


def test_git_inspection_returns_read_only_status(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    response = TestClient(app).post(
        "/api/git/inspect",
        json={"workspace_path": str(tmp_path), "operation": "status"},
    )

    assert response.status_code == 200
    assert response.json()["operation"] == "status"
    assert response.json()["mutating"] is False


def test_git_inspection_rejects_mutating_operation(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    response = TestClient(app).post(
        "/api/git/inspect",
        json={"workspace_path": str(tmp_path), "operation": "push"},
    )

    assert response.status_code == 422


def test_ci_plan_is_read_only_and_detects_project_files(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    (tmp_path / "package.json").write_text('{"scripts":{"test":"vitest run"}}', encoding="utf-8")

    response = TestClient(app).post(
        "/api/ci/plan",
        json={"workspace_path": str(tmp_path)},
    )

    assert response.status_code == 200
    assert response.json()["mutating"] is False
    assert response.json()["checks"] == [["npm", "test"]]


def test_git_inspection_rejects_workspace_escape(tmp_path: Path, monkeypatch):
    set_test_root(tmp_path, monkeypatch)
    response = TestClient(app).post(
        "/api/git/inspect",
        json={"workspace_path": "..", "operation": "status"},
    )

    assert response.status_code == 422


def test_non_git_review_context_is_available_as_empty_read_only_artifact(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(git_ci, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "PROJECT_ROOT", tmp_path)
    (tmp_path / "plain").mkdir()
    result = git_ci.build_git_review_context("plain")
    assert result.available is False
    assert result.status == ""
    assert result.diff == ""
    assert result.warnings == ["Git repository not detected"]


def test_git_review_route_passes_only_bounded_git_context_to_code_review(monkeypatch):
    captured = []

    async def fake_run(request):
        captured.append(request)
        return {
            "agent_id": "code-review",
            "result": "Verdict: review complete",
            "model": "test-model",
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }

    monkeypatch.setattr("app.main.build_git_review_context", lambda _: GitReviewContext(
        available=True,
        status="## feature\n M src/app.py",
        diff="diff --git a/src/app.py b/src/app.py\n+return 2\n",
        warnings=[],
    ))
    monkeypatch.setattr("app.main.run_agent", fake_run)

    response = TestClient(app).post("/api/git/review", json={"workspace_path": "repo"})

    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert response.json()["review"]["agent_id"] == "code-review"
    assert captured[0].agent_id == "code-review"
    assert "feature" in (captured[0].context or "")
    assert "return 2" in (captured[0].diff or "")


def test_git_review_route_does_not_call_model_for_clean_repository(monkeypatch):
    async def fail_if_called(_):
        raise AssertionError("model must not be called for a clean repository")

    monkeypatch.setattr("app.main.build_git_review_context", lambda _: GitReviewContext(
        available=True,
        status="## main",
        diff="",
        warnings=[],
    ))
    monkeypatch.setattr("app.main.run_agent", fail_if_called)

    response = TestClient(app).post("/api/git/review", json={"workspace_path": "repo"})

    assert response.status_code == 200
    assert response.json()["status"] == "no_changes"
    assert response.json()["review"] is None
