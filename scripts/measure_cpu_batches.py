"""Repeatable CPU batching and Python comprehension probes for llama.cpp b10999."""
import argparse
import hashlib
import json
import platform
import socket
import subprocess
import time
from pathlib import Path
from statistics import median

import httpx
import psutil


# Fixed labels, balanced across A/B/C. Never execute model responses.
CASES = [
    ("len(set([2,2,3]))", "A) 2 B) 3 C) 1", "A"),
    ("'abc'[::-1]", "A) abc B) cba C) bc", "B"),
    ("[i*i for i in range(3)]", "A) [1,4,9] B) [0,1,2] C) [0,1,4]", "C"),
    ("bool('False')", "A) False B) None C) True", "C"),
    ("sum(range(2,7,2))", "A) 12 B) 20 C) 6", "A"),
    ("{'x': None}.get('x', 7)", "A) 7 B) None C) KeyError", "B"),
]


def batches(binary, model):
    rows = []
    for order in ("1,2,4", "2,4,1", "4,1,2"):
        result = subprocess.run(
            [binary, "-m", model, "-c", "1024", "-t", "4", "-tb", "4", "-ngl", "0",
             "-b", "2048", "-ub", "512", "-npp", "32", "-ntg", "8",
             "-npl", order, "--output-format", "jsonl"],
            capture_output=True, text=True, encoding="utf8", errors="replace", timeout=300,
        )
        if result.returncode:
            raise RuntimeError(result.stderr[-900:])
        run = [json.loads(s) for s in result.stdout.splitlines() if s.startswith("{")]
        if sorted(r["pl"] for r in run) != [1, 2, 4]:
            raise ValueError(result.stdout[-800:])
        rows.append(run)
        print(order, [(r["pl"], r["speed_tg"]) for r in run], flush=True)
    return rows


def summarize(rows):
    result = {}
    for n in (1, 2, 4):
        samples = [r for run in rows for r in run if r["pl"] == n]
        result[n] = {
            "decode_tokens_s": median(r["speed_tg"] for r in samples),
            "batch_s": median(r["t"] for r in samples),
            "amortized_s": median(r["t"] / n for r in samples),
        }
    return result


def answers(binary, model):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    args = [binary, "-m", model, "-t", "4", "-tb", "4", "-c", "1024", "-np", "1",
            "-ngl", "0", "--host", "127.0.0.1", "--port", str(port)]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        process = psutil.Process(proc.pid)
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=120) as c:
            for _ in range(240):
                if proc.poll() is not None:
                    raise RuntimeError("Server stopped during startup")
                try:
                    if c.get("/health").is_success:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.5)
            else:
                raise TimeoutError("Server startup")
            rows = []
            for code, options, key in [("1+1", "A) 2 B) 3 C) 4", "A"), *CASES]:
                prompt = f"Python 3. What is the result of {code}? {options}. Reply only A, B or C."
                before = process.cpu_times()
                start = time.perf_counter()
                response = c.post("/v1/chat/completions", json={
                    "messages": [{"role": "user", "content": prompt}], "temperature": 0,
                    "seed": 17, "max_tokens": 4, "cache_prompt": False, "stream": False,
                }).raise_for_status().json()
                elapsed = time.perf_counter() - start
                after = process.cpu_times()
                text = response["choices"][0]["message"]["content"].strip()
                rows.append(dict(prompt=prompt, expected=key, answer=text, correct=text == key,
                                 wall_s=elapsed, cpu_s=after.user + after.system - before.user - before.system,
                                 tokens=response["usage"], rss_bytes=process.memory_info().rss))
            return rows[1:]
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bin_dir", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("models", type=Path, nargs="+")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    suffix = ".exe" if platform.system() == "Windows" else ""
    for model in args.models:
        with model.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        target = args.output / (model.stem + ".json")
        print(model.name, digest, flush=True)
        runs = batches(args.bin_dir / ("llama-batched-bench" + suffix), model)
        data = dict(model=model.name, sha256=digest, size=model.stat().st_size,
                    runs=runs, medians=summarize(runs))
        target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")
        data["cases"] = answers(args.bin_dir / ("llama-server" + suffix), model)
        target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")
        print(sum(r["correct"] for r in data["cases"]), "of", len(CASES), flush=True)


if __name__ == "__main__":
    main()
