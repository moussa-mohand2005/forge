"""Compare quantization levels of the same model (checklist section 4).

generate: start llama-server on one GGUF file, record load time, peak working
          set, per-request speed, and save the code it writes for fixed tasks.
evaluate: run every saved solution against hidden unit tests inside the Docker
          sandbox (never on the host) and report the pass rate per level.

Usage:
  python scripts/measure_quantization.py generate --model <file.gguf> --label q4 --out docs/section4-quant
  python scripts/measure_quantization.py evaluate --out docs/section4-quant
"""
from __future__ import annotations

import argparse
import asyncio
import json
import hashlib
import math
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
PORT = 8084
SERVER = Path(r"C:\Users\LENOVO\Tools\llama.cpp\b10999\llama-server.exe")
SYSTEM = "You are a careful Python programmer. Reply with one ```python code block and nothing else."

# (id, instruction, test body). Tests are never shown to the model.
TASKS = [
    ("clamp", "Write `clamp(x, lo, hi)` returning x limited to the inclusive range [lo, hi].",
     "assert clamp(5, 0, 10) == 5\nassert clamp(-3, 0, 10) == 0\nassert clamp(99, 0, 10) == 10\nassert clamp(0, 0, 0) == 0"),
    ("is_palindrome", "Write `is_palindrome(s)` that ignores case and every non-alphanumeric character.",
     "assert is_palindrome('A man, a plan, a canal: Panama')\nassert not is_palindrome('hello')\nassert is_palindrome('')\nassert is_palindrome('No lemon, no melon')"),
    ("merge_intervals", "Write `merge_intervals(intervals)` that merges overlapping or touching [start, end] lists and returns them sorted by start.",
     "assert merge_intervals([[1,3],[2,6],[8,10]]) == [[1,6],[8,10]]\nassert merge_intervals([[1,4],[4,5]]) == [[1,5]]\nassert merge_intervals([]) == []\nassert merge_intervals([[5,6],[1,2]]) == [[1,2],[5,6]]"),
    ("fib", "Write `fib(n)` returning the n-th Fibonacci number with fib(0) == 0 and fib(1) == 1, without recursion.",
     "assert [fib(i) for i in range(8)] == [0,1,1,2,3,5,8,13]\nassert fib(50) == 12586269025"),
    ("parse_kv", "Write `parse_kv(text)` turning 'a=1; b=2' into {'a': '1', 'b': '2'}: pairs are separated by ';', keys and values are stripped, and empty segments are ignored.",
     "assert parse_kv('a=1; b=2') == {'a': '1', 'b': '2'}\nassert parse_kv('') == {}\nassert parse_kv('x = y ;;') == {'x': 'y'}"),
    ("rle_encode", "Write `rle_encode(s)` for run-length encoding: 'aaabcc' becomes 'a3b1c2' and '' becomes ''.",
     "assert rle_encode('aaabcc') == 'a3b1c2'\nassert rle_encode('') == ''\nassert rle_encode('z') == 'z1'\nassert rle_encode('aabbaa') == 'a2b2a2'"),
    ("second_largest", "Write `second_largest(nums)` returning the second largest distinct value, or None when there are fewer than two distinct values.",
     "assert second_largest([3,1,4,4,2]) == 3\nassert second_largest([7,7]) is None\nassert second_largest([]) is None\nassert second_largest([-1,-2]) == -2"),
    ("flatten", "Write `flatten(items)` that flattens arbitrarily nested lists into one flat list, keeping order.",
     "assert flatten([1,[2,[3,[4]],5]]) == [1,2,3,4,5]\nassert flatten([]) == []\nassert flatten([[],[[]]]) == []\nassert flatten(['a',['b']]) == ['a','b']"),
]


def _code(text: str) -> str:
    match = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.S)
    return (match.group(1) if match else text).strip() + "\n"


def generate(args) -> int:
    out = args.out / args.label
    (out / "solutions").mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    with (out / "server.log").open("w", encoding="utf-8") as log:
        server = subprocess.Popen([str(SERVER), "-m", str(args.model), "-c", "4096", "-t", str(args.threads),
                                   "-np", "1", "--host", "127.0.0.1", "--port", str(PORT)],
                                  stdout=log, stderr=subprocess.STDOUT)
    peak = {"rss": 0}
    stop = threading.Event()

    def sample():
        proc = psutil.Process(server.pid)
        while not stop.is_set():
            try:
                peak["rss"] = max(peak["rss"], proc.memory_info().rss)
            except psutil.Error:
                return
            time.sleep(0.5)

    threading.Thread(target=sample, daemon=True).start()
    report = {"label": args.label, "model": args.model.name, "model_bytes": args.model.stat().st_size,
              "threads": args.threads, "context": 4096, "temperature": 0, "seed": 17, "tasks": []}
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{PORT}", timeout=900, trust_env=False) as client:
            while True:
                if server.poll() is not None:
                    raise RuntimeError("llama-server exited during load")
                if time.monotonic() - started > args.load_timeout:
                    raise TimeoutError("model did not load in time")
                try:
                    if client.get("/health", timeout=3).json().get("status") == "ok":
                        break
                except (httpx.HTTPError, ValueError):
                    pass
                time.sleep(2)
            report["load_seconds"] = round(time.monotonic() - started, 1)
            report["rss_after_load_bytes"] = psutil.Process(server.pid).memory_info().rss
            for task_id, instruction, _tests in TASKS:
                begin = time.monotonic()
                row = {"id": task_id, "status": "failed"}
                try:
                    raw = client.post("/v1/chat/completions", json={
                        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": instruction}],
                        "temperature": 0, "seed": 17, "max_tokens": 400, "stream": False}).raise_for_status().json()
                    choice = raw["choices"][0]
                    timings = raw.get("timings", {})
                    (out / "solutions" / f"sol_{task_id}.py").write_text(_code(choice["message"]["content"]), encoding="utf-8")
                    row.update(status="completed", finish_reason=choice.get("finish_reason"),
                               prompt_tokens=timings.get("prompt_n"), output_tokens=timings.get("predicted_n"),
                               prompt_tokens_per_second=timings.get("prompt_per_second"),
                               output_tokens_per_second=timings.get("predicted_per_second"),
                               raw_content=choice["message"]["content"])
                except (httpx.HTTPError, KeyError, IndexError, ValueError) as error:
                    row["error"] = type(error).__name__
                row["seconds"] = round(time.monotonic() - begin, 2)
                report["tasks"].append(row)
                print(f"{args.label} {task_id}: {row['status']} {row['seconds']}s "
                      f"{row.get('output_tokens_per_second')} tok/s", flush=True)
    except (RuntimeError, TimeoutError) as error:
        report["error"] = str(error)
    finally:
        stop.set()
        server.terminate()
        try:
            server.wait(timeout=30)
        except subprocess.TimeoutExpired:
            server.kill()
    done = [t for t in report["tasks"] if valid_task(t)]
    report["generation_complete"] = generation_complete(report)
    report["peak_rss_bytes"] = peak["rss"]
    report["mean_output_tokens_per_second"] = round(sum(t["output_tokens_per_second"] for t in done) / len(done), 3) if done else None
    report["mean_prompt_tokens_per_second"] = round(sum(t["prompt_tokens_per_second"] for t in done) / len(done), 3) if done else None
    report["total_generation_seconds"] = round(sum(t["seconds"] for t in report["tasks"]), 1)
    (out / "generation.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "tasks"}, indent=2))
    return 0 if report["generation_complete"] else 1


def valid_task(task):
    return (task.get("status") == "completed" and task.get("finish_reason") == "stop"
            and isinstance(task.get("raw_content"), str)
            and all(isinstance(task.get(k), (int, float)) and math.isfinite(task[k]) and task[k] > 0
                    for k in ("prompt_tokens_per_second", "output_tokens_per_second")))


def generation_complete(report):
    rows = report.get("tasks", [])
    return (not report.get("error") and len(rows) == len(TASKS)
            and {r.get("id") for r in rows} == {t[0] for t in TASKS}
            and all(valid_task(r) for r in rows))


def verified_solutions(directory):
    report = json.loads((directory / "generation.json").read_text(encoding="utf-8"))
    if not generation_complete(report):
        raise ValueError("Incomplete generation record")
    sources = {}
    for row in report["tasks"]:
        source = (directory / "solutions" / f"sol_{row['id']}.py").read_text(encoding="utf-8")
        if source != _code(row["raw_content"]):
            raise ValueError(f"Solution does not match generation: {row['id']}")
        sources[row['id']] = source
    return sources


def score_tests(output, exit_code):
    outcomes = {}
    for task, name, outcome in re.findall(
            r"^tests/test_(\w+)\.py::test_(\w+) (PASSED|FAILED|ERROR|SKIPPED)(?:\s|$)", output, re.M):
        if task == name and task in {t[0] for t in TASKS}:
            outcomes[task] = outcome
    passed = sorted(k for k, v in outcomes.items() if v == "PASSED")
    failed = sorted(k for k, v in outcomes.items() if v in {"FAILED", "ERROR"})
    missing = sorted({t[0] for t in TASKS} - set(passed) - set(failed))
    return {"passed_tasks": passed, "failed_tasks": failed, "unexecuted_tasks": missing,
            "pass_rate": round(len(passed) / len(TASKS), 3),
            "evaluation_complete": not missing and exit_code in (0, 1)
            and (exit_code != 0 or not failed)}


def evaluate(args) -> int:
    import app.sandbox as sandbox
    from app.docker_sandbox import DockerSandboxRequest, docker_readiness, run_docker_sandbox_async

    readiness = docker_readiness()
    if not readiness.get("ready"):
        print("Docker sandbox not ready:", readiness)
        return 2
    summary = {}
    for label_dir in sorted(p for p in args.out.iterdir() if (p / "solutions").is_dir()):
        try:
            sources = verified_solutions(label_dir)
        except (OSError, ValueError) as error:
            summary[label_dir.name] = {"evaluation_complete": False, "error": str(error)}
            continue
        with tempfile.TemporaryDirectory(prefix="forge-quant-") as raw:
            root = Path(raw)
            work = root / "work"
            (work / "tests").mkdir(parents=True)
            (work / "conftest.py").write_text("", encoding="utf-8")
            for task_id, _instruction, tests in TASKS:
                (work / f"sol_{task_id}.py").write_text(
                    sources[task_id],
                    encoding="utf-8")
                body = "\n".join("    " + line for line in tests.splitlines())
                (work / "tests" / f"test_{task_id}.py").write_text(
                    f"from sol_{task_id} import {task_id}\n\n\ndef test_{task_id}():\n{body}\n", encoding="utf-8")
            sandbox.PROJECT_ROOT = root
            result = asyncio.run(run_docker_sandbox_async(DockerSandboxRequest(
                workspace_path="work", command=["pytest", "-v", "--tb=short"], timeout_seconds=120, approved=True)))
        output = f"{result.stdout}\n{result.stderr}"
        score = score_tests(output, result.exit_code)
        score["evaluation_complete"] &= result.status in {"completed", "failed"}
        summary[label_dir.name] = {"sandbox_status": result.status, "exit_code": result.exit_code,
                                   "test_summary": result.test_summary, **score,
                                   "solution_sha256": {k: hashlib.sha256(v.encode()).hexdigest() for k, v in sources.items()},
                                   "stdout": output}
        print(label_dir.name, "passed", len(score['passed_tasks']), "/", len(TASKS))
    (args.out / "functional.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if summary and all(r["evaluation_complete"] for r in summary.values()) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    gen = sub.add_parser("generate")
    gen.add_argument("--model", type=Path, required=True)
    gen.add_argument("--label", required=True)
    gen.add_argument("--out", type=Path, required=True)
    gen.add_argument("--threads", type=int, default=8)
    gen.add_argument("--load-timeout", type=int, default=600)
    ev = sub.add_parser("evaluate")
    ev.add_argument("--out", type=Path, required=True)
    parsed = parser.parse_args()
    raise SystemExit(generate(parsed) if parsed.mode == "generate" else evaluate(parsed))
