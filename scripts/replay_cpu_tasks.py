"""Replay recorded solutions with one time-limited Docker container per task."""
import hashlib
import json
import sys
import tempfile
from pathlib import Path

from measure_quantization import TASKS, _code, generation_complete
from app import sandbox
from app.docker_sandbox import DockerSandboxRequest, run_docker_sandbox


def replay(record):
    data = json.loads(record.read_text(encoding="utf8"))
    if not generation_complete(data):
        raise ValueError(f"Incomplete record {record}")
    sources = {r["id"]: _code(r["raw_content"]) for r in data["tasks"]}
    rows = []
    for name, _, tests in TASKS:
        source = sources[name]
        body = "\n".join("    " + line for line in tests.splitlines())
        with tempfile.TemporaryDirectory(prefix="forge-case-") as tmp:
            root = Path(tmp)
            work = root / "work"
            work.mkdir()
            (work / f"sol_{name}.py").write_text(source, encoding="utf8")
            (work / f"test_{name}.py").write_text(
                f"from sol_{name} import {name}\n\ndef test_{name}():\n{body}\n", encoding="utf8")
            previous = sandbox.PROJECT_ROOT
            try:
                sandbox.PROJECT_ROOT = root
                result = run_docker_sandbox(DockerSandboxRequest(
                    workspace_path="work", command=["pytest", "-q"], timeout_seconds=20, approved=True))
            finally:
                sandbox.PROJECT_ROOT = previous
        if result.status == "timed_out":
            outcome = "timeout"
        elif result.exit_code == 0 and "1 passed" in result.stdout:
            outcome = "passed"
        elif result.exit_code == 1 and "1 failed" in result.stdout:
            outcome = "failed"
        else:
            raise RuntimeError(str(result)[:700])
        print(data["label"], name, outcome, flush=True)
        rows.append(dict(task=name, outcome=outcome, exit_code=result.exit_code,
                         sha256=hashlib.sha256(source.encode()).hexdigest()))
    return rows


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit("Usage: replay_cpu_tasks.py output.json generation.json [...]")
    output = Path(sys.argv[1])
    scores = {}
    for path in sys.argv[2:]:
        record = Path(path)
        label = json.loads(record.read_text(encoding="utf8"))["label"]
        if label in scores:
            raise ValueError("Repeated model label")
        scores[label] = replay(record)
        output.write_text(json.dumps(scores, indent=2) + "\n", encoding="utf8")
