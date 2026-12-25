"""Run real Docker tests and an approval check against a temporary Forge workspace."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from e2e_forge_path import init

ROOT = Path(__file__).resolve().parents[1]


def exercise(root):
    init(root)
    files = subprocess.check_output(
        ["git", "ls-files", "-z", "sample-frontend-app"], cwd=ROOT
    ).decode().split("\0")
    for name in filter(None, files):
        target = root / name
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes((ROOT / name).read_bytes())

    os.environ["FORGE_WORKSPACE_ROOT"] = str(root)
    sys.path.insert(0, str(ROOT / "backend"))
    from app.main import app

    events = []
    with TestClient(app) as client:
        def run(project, command, expected, marker):
            response = client.post("/api/sandbox/docker/run", json={
                "workspace_path": project, "command": command,
                "approved": True, "timeout_seconds": 120,
            })
            response.raise_for_status()
            result = response.json()
            if result["exit_code"] != expected or marker not in result["stdout"]:
                raise RuntimeError(str(result)[-1000:])
            events.append(dict(project=project, command=command, exit_code=expected, observed=marker))

        run("sample-frontend-app", ["npm", "test"], 0, "5 passed")
        run("demo-service", ["pytest", "-q"], 0, "2 passed")
        tests = root / "demo-service/tests/test_calc.py"
        with tests.open("a", encoding="utf8") as out:
            out.write('\nimport pytest\n\ndef test_zero():\n'
                      '    with pytest.raises(ValueError, match="division by zero"):\n'
                      '        divide(1, 0)\n')
        run("demo-service", ["pytest", "-q"], 1, "ZeroDivisionError")
        change = dict(workspace_path="demo-service", file_path="calc.py",
                      expected_text="    return a / b",
                      replacement_text='    if b == 0:\n        raise ValueError("division by zero")\n    return a / b')
        for approved, expected in ((False, 409), (True, 200)):
            response = client.post("/api/files/edit", json={**change, "approved": approved})
            applied = change["replacement_text"] in (root / "demo-service/calc.py").read_text()
            if response.status_code != expected or applied != approved:
                raise RuntimeError(response.text[:300])
            events.append(dict(approved=approved, http=response.status_code, applied=applied))
        run("demo-service", ["pytest", "-q"], 0, "3 passed")
    return events


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="forge-acceptance-") as workspace:
        print(json.dumps(exercise(Path(workspace)), indent=2))
