"""Run a model-free end-to-end Forge smoke demo for local development."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import app.sandbox as sandbox  # noqa: E402
import app.git_ci as git_ci  # noqa: E402
from app.main import app  # noqa: E402


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="forge-demo-") as directory:
        root = Path(directory)
        project = root / "demo-project"
        project.mkdir()
        (project / "package.json").write_text(
            json.dumps({"scripts": {"test": "vitest run", "build": "vite build"}}),
            encoding="utf-8",
        )
        (project / "unsafe.py").write_text("value = eval(user_input)\n", encoding="utf-8")
        (project / ".env").write_text("DEMO_SECRET=not-read\n", encoding="utf-8")

        old_root = sandbox.PROJECT_ROOT
        old_git_root = git_ci.PROJECT_ROOT
        sandbox.PROJECT_ROOT = root
        git_ci.PROJECT_ROOT = root
        try:
            client = TestClient(app)
            plan = client.post("/api/ci/plan", json={"workspace_path": "demo-project"})
            quality = client.post("/api/quality/scan", json={"workspace_path": "demo-project"})
            security = client.post("/api/security/audit", json={"workspace_path": "demo-project"})
            tools = client.get("/api/tools")
            responses = {"ci_plan": plan, "quality": quality, "security": security, "tools": tools}
            failures = {
                name: {"status_code": response.status_code, "body": response.json()}
                for name, response in responses.items()
                if response.status_code != 200
            }
            if failures:
                raise SystemExit(json.dumps({"status": "failed", "failures": failures}))
            payload = {
                "status": "passed",
                "checks": {
                    "ci_checks": plan.json()["checks"],
                    "quality_findings": len(quality.json()["findings"]),
                    "sensitive_filenames": len(security.json()["sensitive_files"]),
                    "tools": [item["name"] for item in tools.json()],
                },
                "model_calls": False,
                "browser_used": False,
            }
            print(json.dumps(payload, indent=2))
        finally:
            sandbox.PROJECT_ROOT = old_root
            git_ci.PROJECT_ROOT = old_git_root


if __name__ == "__main__":
    main()
