"""End-to-end check of Forge's real HTTP API with the fine-tuned adapter (checklist 13, item 1).

Path: project manifest -> context selection -> Git review (code-review agent) -> generated tests ->
debugging agent fix -> file edit refused without approval, applied with approval -> tests re-run
in the Docker sandbox -> CI plan -> metrics and audit summaries.

Two phases, because this laptop cannot hold the 7B model and Docker in RAM together:
  model  : backend + llama-server (+ LoRA) running, Docker off. Model-backed stages.
  docker : backend running, llama-server off, Docker on. Execution, edit, re-test, CI/audit.

The backend must be started with FORGE_WORKSPACE_ROOT=<root> (the demo repo is created there).

Usage:
  python scripts/e2e_forge_path.py init   <root>
  python scripts/e2e_forge_path.py model  <root> <report.json>
  python scripts/e2e_forge_path.py docker <root> <report.json>
"""
import json, re, subprocess, sys, time
from pathlib import Path

import httpx

API = "http://127.0.0.1:8000"
REPO = "demo-service"
CALC_V1 = "def add(a, b):\n    return a + b\n"
CALC_PR = ("def add(a, b):\n    return a + b\n\n\n"
           "def divide(a, b):\n    \"\"\"Return a divided by b.\"\"\"\n    return a / b\n")
TESTS = "from calc import add, divide\n\n\ndef test_add():\n    assert add(2, 3) == 5\n\n\ndef test_divide():\n    assert divide(6, 2) == 3\n"


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


def init(root: Path):
    repo = root / REPO
    if repo.exists():
        raise SystemExit(f"{repo} exists; use a fresh root")
    (repo / "tests").mkdir(parents=True)
    (repo / "calc.py").write_text(CALC_V1, encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text("from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n", encoding="utf-8")
    (repo / "requirements.txt").write_text("pytest\n", encoding="utf-8")
    git(repo, "init", "-q"); git(repo, "config", "user.email", "demo@example.invalid"); git(repo, "config", "user.name", "demo")
    git(repo, "add", "."); git(repo, "commit", "-qm", "initial add()")
    (repo / "calc.py").write_text(CALC_PR, encoding="utf-8")                 # the uncommitted "PR"
    (repo / "tests" / "test_calc.py").write_text(TESTS, encoding="utf-8")
    print("demo repo ready:", repo)


def call(client, method, path, stage, report, **kw):
    t0 = time.perf_counter()
    try:
        r = client.request(method, path, **kw)
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text
        row = {"stage": stage, "http": r.status_code, "seconds": round(time.perf_counter() - t0, 1), "body": body}
    except httpx.HTTPError as error:
        row = {"stage": stage, "http": None, "error": type(error).__name__, "seconds": round(time.perf_counter() - t0, 1)}
    report["stages"].append(row)
    print(f"{stage}: HTTP {row.get('http')} in {row['seconds']}s", flush=True)
    return row


def model_phase(root: Path, out: Path):
    report = {"phase_model": time.strftime("%Y-%m-%d %H:%M"), "stages": []}
    calc = (root / REPO / "calc.py").read_text(encoding="utf-8")
    with httpx.Client(base_url=API, timeout=1800, trust_env=False) as c:
        call(c, "GET", "/api/model/status", "model.status", report)
        call(c, "POST", "/api/project/manifest", "project.manifest", report, json={"workspace_path": REPO})
        call(c, "POST", "/api/context/select", "context.select", report,
             json={"selected_file": f"{REPO}/calc.py", "selected_content": calc,
                   "candidates": [{"path": f"{REPO}/tests/test_calc.py", "kind": "test",
                                   "content": (root / REPO / "tests" / "test_calc.py").read_text(encoding="utf-8")}]})
        call(c, "POST", "/api/git/review", "git.review (code-review agent)", report, json={"workspace_path": REPO})
        call(c, "POST", "/api/tests/generate", "tests.generate", report,
             json={"file_path": "calc.py", "file_content": calc, "test_kind": "regression"})
        call(c, "POST", "/api/agents/run", "fix.propose (debugging agent)", report,
             json={"agent_id": "debugging", "file_path": "calc.py", "code": calc, "language": "python",
                   "task": "Repository: demo-service\n\nReported failure / issue:\ndivide(1, 0) crashes with ZeroDivisionError "
                           "instead of raising ValueError('division by zero'). Fix calc.py."})
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


def fix_from_diff(answer: str):
    """(expected_text, replacement_text) from the first unified-diff hunk of calc.py, or None."""
    m = re.search(r"\+\+\+ b/(?:demo-service/)?calc\.py\n(@@.*?)(?=\ndiff --git|\Z)", answer, re.S)
    if not m:
        return None
    old, new = [], []
    for line in m.group(1).splitlines()[1:]:
        if line.startswith("@@"):
            break
        if line.startswith("-"):
            old.append(line[1:])
        elif line.startswith("+"):
            new.append(line[1:])
        elif line.startswith(" ") or line == "":
            old.append(line[1:]); new.append(line[1:])
        elif line.startswith("```"):
            break
    while old and new and old[-1] == "" and new[-1] == "":
        old.pop(); new.pop()
    return ("\n".join(old), "\n".join(new)) if old != new else None


def docker_phase(root: Path, out: Path):
    report = json.loads(out.read_text(encoding="utf-8"))
    # re-running this phase replaces the previous docker-phase stages; model-phase answers are kept
    last_model = max(i for i, s in enumerate(report["stages"]) if s["stage"].startswith("fix.propose"))
    report["previous_docker_runs"] = report.get("previous_docker_runs", []) + (
        [report["stages"][last_model + 1:]] if len(report["stages"]) > last_model + 1 else [])
    report["stages"] = report["stages"][:last_model + 1]
    report["phase_docker"] = time.strftime("%Y-%m-%d %H:%M")
    gen = next((s for s in report["stages"] if s["stage"] == "tests.generate"), {})
    fix = next((s for s in report["stages"] if s["stage"].startswith("fix.propose")), {})
    test_code = gen.get("body", {}).get("test_code") if isinstance(gen.get("body"), dict) else None
    with httpx.Client(base_url=API, timeout=600, trust_env=False) as c:
        call(c, "GET", "/api/sandbox/docker/readiness", "docker.readiness", report)
        run = lambda stage: call(c, "POST", "/api/sandbox/docker/run", stage, report,
                                 json={"workspace_path": REPO, "command": ["pytest", "-q"], "approved": True, "timeout_seconds": 120})
        run("tests.existing (before fix)")
        if test_code:
            call(c, "POST", "/api/tests/validate", "tests.generated.validate (before fix)", report,
                 json={"workspace_path": REPO, "test_path": "tests/test_generated.py", "test_code": test_code,
                       "runner": "pytest", "approved": True})
        answer = fix.get("body", {}).get("result", "") if isinstance(fix.get("body"), dict) else ""
        edit = fix_from_diff(answer)
        report["fix_parsed"] = edit is not None
        if edit:
            body = {"workspace_path": REPO, "file_path": "calc.py", "expected_text": edit[0], "replacement_text": edit[1]}
            call(c, "POST", "/api/files/edit", "fix.apply WITHOUT approval (must be refused)", report, json={**body, "approved": False})
            call(c, "POST", "/api/files/edit", "fix.apply with approval", report, json={**body, "approved": True})
            report["calc_after_fix"] = (root / REPO / "calc.py").read_text(encoding="utf-8")
        run("tests.existing (after fix)")
        if test_code:
            call(c, "POST", "/api/tests/validate", "tests.generated.validate (after fix)", report,
                 json={"workspace_path": REPO, "test_path": "tests/test_generated.py", "test_code": test_code,
                       "runner": "pytest", "approved": True})
        call(c, "POST", "/api/ci/plan", "ci.plan", report, json={"workspace_path": REPO})
        call(c, "GET", "/api/metrics/summary", "monitoring.metrics", report)
        call(c, "GET", "/api/audit/summary", "audit.summary", report)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    mode, root = sys.argv[1], Path(sys.argv[2])
    if mode == "init":
        init(root)
    elif mode == "model":
        model_phase(root, Path(sys.argv[3]))
    elif mode == "docker":
        docker_phase(root, Path(sys.argv[3]))
