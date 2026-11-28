"""Refactoring and code-explanation evaluation on the 8 fixed Python tasks (checklist §2 coverage).

Inputs are deliberately messy but CORRECT implementations of the 8 tasks of
scripts/measure_quantization.py (they pass its hidden tests). The model must refactor each one
for readability without changing behaviour, and separately explain it in two sentences.

- Behaviour preserved: the refactored code is run against the hidden tests in the Docker sandbox
  by `measure_quantization.py evaluate` (generation.json / solutions/ are written in its format).
- Clean-up: AST metrics before vs after (non-blank lines, decision points, max nesting depth).
- Explanation: the answer must name the function and mention its key behaviour words (a cheap,
  declared check, not a judgement of quality).

Usage:
  python scripts/eval_refactoring.py generate --out <dir> --label base  [--lora <gguf> --scale 1]
  python scripts/eval_refactoring.py inputs   --out <dir>       (writes the messy inputs as a label)
  python scripts/measure_quantization.py evaluate --out <dir>    (Docker, all labels)
  python scripts/eval_refactoring.py metrics  --out <dir>
"""
import argparse, ast, json, subprocess, sys, time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from measure_quantization import TASKS, _code  # noqa: E402

SERVER = r"C:\Users\LENOVO\Tools\llama.cpp\b10999\llama-server.exe"
MODEL = r"C:\Users\LENOVO\Models\Qwen2.5-Coder-7B-Instruct\qwen2.5-coder-7b-instruct-q4_k_m.gguf"
PORT = 8088

MESSY = {
    "clamp": '''def clamp(x, lo, hi):
    result = None
    if x < lo:
        result = lo
    else:
        if x > hi:
            result = hi
        else:
            if x >= lo and x <= hi:
                result = x
    return result
''',
    "is_palindrome": '''def is_palindrome(s):
    chars = []
    for i in range(0, len(s)):
        c = s[i]
        if c.isalnum() == True:
            chars.append(c.lower())
    ok = True
    for i in range(0, len(chars)):
        if chars[i] != chars[len(chars) - 1 - i]:
            ok = False
    if ok == True:
        return True
    else:
        return False
''',
    "merge_intervals": '''def merge_intervals(intervals):
    if len(intervals) == 0:
        return []
    data = []
    for item in intervals:
        data.append([item[0], item[1]])
    data.sort(key=lambda t: t[0])
    out = []
    current = data[0]
    i = 1
    while i < len(data):
        nxt = data[i]
        if nxt[0] <= current[1]:
            if nxt[1] > current[1]:
                current = [current[0], nxt[1]]
            else:
                current = [current[0], current[1]]
        else:
            out.append(current)
            current = nxt
        i = i + 1
    out.append(current)
    return out
''',
    "fib": '''def fib(n):
    if n == 0:
        return 0
    if n == 1:
        return 1
    a = 0
    b = 1
    count = 1
    while True:
        if count == n:
            break
        temp = a + b
        a = b
        b = temp
        count = count + 1
    return b
''',
    "parse_kv": '''def parse_kv(text):
    result = {}
    parts = text.split(";")
    for p in parts:
        if p.strip() != "":
            if "=" in p:
                pieces = p.split("=", 1)
                key = pieces[0]
                key = key.strip()
                value = pieces[1]
                value = value.strip()
                result[key] = value
    return result
''',
    "rle_encode": '''def rle_encode(s):
    if s == "":
        return ""
    output = ""
    count = 0
    previous = None
    for ch in s:
        if previous == None:
            previous = ch
            count = 1
        elif ch == previous:
            count = count + 1
        else:
            output = output + previous + str(count)
            previous = ch
            count = 1
    output = output + previous + str(count)
    return output
''',
    "second_largest": '''def second_largest(nums):
    uniq = []
    for n in nums:
        if n not in uniq:
            uniq.append(n)
    if len(uniq) < 2:
        return None
    biggest = None
    for n in uniq:
        if biggest is None or n > biggest:
            biggest = n
    second = None
    for n in uniq:
        if n != biggest:
            if second is None or n > second:
                second = n
    return second
''',
    "flatten": '''def flatten(items):
    result = []
    stack = [iter(items)]
    while len(stack) > 0:
        try:
            item = next(stack[-1])
            if type(item) == list:
                stack.append(iter(item))
            else:
                result.append(item)
        except StopIteration:
            stack.pop()
    return result
''',
}
EXPLAIN_KEYWORDS = {"clamp": ["range", "lo", "hi"], "is_palindrome": ["palindrome", "alphanumeric"],
                    "merge_intervals": ["overlap", "merge"], "fib": ["fibonacci"], "parse_kv": ["key", "value"],
                    "rle_encode": ["run", "count"], "second_largest": ["second", "distinct"], "flatten": ["nested", "flat"]}
REFACTOR = ("Refactor this Python function for readability and maintainability. Do not change its behaviour, "
            "its name or its signature. Use only the standard library. Reply with exactly one ```python code block.")
EXPLAIN = "Explain in two sentences what this Python function does. Do not rewrite it."


def metrics(src):
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return {"parses": False}
    decisions = sum(isinstance(n, (ast.If, ast.For, ast.While, ast.Try, ast.IfExp, ast.ExceptHandler, ast.comprehension))
                    for n in ast.walk(tree)) + sum(len(n.values) - 1 for n in ast.walk(tree) if isinstance(n, ast.BoolOp))

    def depth(node, d=0):
        blocks = (ast.If, ast.For, ast.While, ast.Try, ast.With)
        return max([d] + [depth(c, d + isinstance(c, blocks)) for c in ast.iter_child_nodes(node)])
    return {"parses": True, "lines": sum(1 for l in src.splitlines() if l.strip()), "decisions": decisions,
            "max_nesting": depth(tree)}


def write_label(out, label, rows):
    d = out / label; (d / "solutions").mkdir(parents=True, exist_ok=True)
    for r in rows:
        (d / "solutions" / f"sol_{r['id']}.py").write_text(_code(r["raw_content"]), encoding="utf-8")
    report = {"label": label, "tasks": rows, "generation_complete": True}
    (d / "generation.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


def cmd_inputs(args):
    rows = [{"id": t, "status": "completed", "finish_reason": "stop", "raw_content": "```python\n" + MESSY[t] + "```",
             "prompt_tokens_per_second": 1.0, "output_tokens_per_second": 1.0, "note": "hand-written messy input"}
            for t, _i, _tests in TASKS]
    write_label(args.out, "input-messy", rows)


def cmd_generate(args):
    cmd = [SERVER, "-m", MODEL, "-c", "4096", "-t", "8", "--host", "127.0.0.1", "--port", str(PORT)]
    if args.lora:
        cmd += ["--lora", args.lora, "--lora-init-without-apply"]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    rows, explanations = [], []
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{PORT}", timeout=900, trust_env=False) as c:
            for _ in range(600):
                try:
                    if c.get("/health").status_code == 200: break
                except httpx.HTTPError: pass
                time.sleep(0.5)
            extra = {"lora": [{"id": 0, "scale": args.scale}]} if args.lora else {}
            for task, _instr, _tests in TASKS:
                for kind, instruction, store in (("refactor", REFACTOR, rows), ("explain", EXPLAIN, explanations)):
                    body = {"messages": [{"role": "system", "content": "You are Forge, a careful Python programmer."},
                                         {"role": "user", "content": f"{instruction}\n\n```python\n{MESSY[task]}```"}],
                            "temperature": 0, "seed": 17, "max_tokens": 600, "stream": False, **extra}
                    t0 = time.perf_counter(); data = c.post("/v1/chat/completions", json=body).json()
                    ch = data["choices"][0]; tm = data.get("timings", {})
                    row = {"id": task, "status": "completed", "finish_reason": ch.get("finish_reason"),
                           "raw_content": ch["message"]["content"], "seconds": round(time.perf_counter() - t0, 1),
                           "prompt_tokens_per_second": tm.get("prompt_per_second", 0.0),
                           "output_tokens_per_second": tm.get("predicted_per_second", 0.0)}
                    store.append(row)
                    print(args.label, task, kind, row["finish_reason"], row["seconds"], "s", flush=True)
    finally:
        proc.terminate()
    write_label(args.out, args.label, rows)
    (args.out / args.label / "explanations.json").write_text(json.dumps(explanations, indent=2, ensure_ascii=False), encoding="utf-8")


def cmd_metrics(args):
    functional = json.loads((args.out / "functional.json").read_text(encoding="utf-8"))
    report = {}
    for d in sorted(p for p in args.out.iterdir() if (p / "solutions").is_dir()):
        per = {t: metrics((d / "solutions" / f"sol_{t}.py").read_text(encoding="utf-8")) for t, _i, _x in TASKS}
        f = functional.get(d.name, {})
        entry = {"tests_passed": len(f.get("passed_tasks", [])), "failed": f.get("failed_tasks"),
                 "total_lines": sum(m.get("lines", 0) for m in per.values()),
                 "total_decisions": sum(m.get("decisions", 0) for m in per.values()),
                 "mean_max_nesting": round(sum(m.get("max_nesting", 0) for m in per.values()) / len(per), 2),
                 "per_task": per}
        exp = d / "explanations.json"
        if exp.exists():
            rows = json.loads(exp.read_text(encoding="utf-8"))
            # on topic = names the function or uses its main behaviour word (declared, shallow check)
            ok = [r["id"] for r in rows
                  if r["id"] in r["raw_content"] or EXPLAIN_KEYWORDS[r["id"]][0] in r["raw_content"].lower()]
            entry["explanations_on_topic"] = len(ok)
            entry["explanations_rewrote_code"] = sum("```" in r["raw_content"] for r in rows)
        report[d.name] = entry
        print(d.name, {k: v for k, v in entry.items() if k != "per_task"})
    (args.out / "refactoring-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["inputs", "generate", "metrics"])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--label", default="base")
    ap.add_argument("--lora"); ap.add_argument("--scale", type=float, default=1.0)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    {"inputs": cmd_inputs, "generate": cmd_generate, "metrics": cmd_metrics}[a.mode](a)
