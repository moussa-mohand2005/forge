"""Pinned local Qwen probes, with explicit adapter scales and resumable output."""

import argparse
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "benchmarks/rag-study"
REV = "e7228cd43519881e0c131ace3ea1f5242a7349c1"
SERVER = "http://127.0.0.1:8080"
MODES = ["none", "selector", "bm25", "vector", "graph", "pair", "triple"]
PANEL = ["S11", "S16", "F11", "F16", "F60"]
CASES = ["readUserID", "parse_http_response"]
SETTINGS = dict(temperature=0, seed=42, stream=False)
sys.path.insert(0, str(ROOT / "backend"))


def pinned(path):
    snapshot_repo = os.environ.get("FORGE_RAG_SNAPSHOT_REPO")
    if not snapshot_repo:
        raise RuntimeError(
            "Set FORGE_RAG_SNAPSHOT_REPO to a private clone of the original study history. "
            "To rescore the published artifacts without that snapshot, run scripts/score_rag.py."
        )
    return subprocess.check_output(
        ["git", "show", f"{REV}:{path}"], cwd=snapshot_repo
    ).decode("utf-8-sig")


def generate(client, messages, scale, limit):
    start = perf_counter()
    payload = dict(
        **SETTINGS, messages=messages, max_tokens=limit, lora=[dict(id=0, scale=scale)]
    )
    r = client.post("/v1/chat/completions", json=payload)
    r.raise_for_status()
    data = r.json()
    choice = data["choices"][0]
    return dict(
        output=choice["message"]["content"],
        finish=choice["finish_reason"],
        usage=data["usage"],
        seconds=round(perf_counter() - start, 3),
    )


def run_test(answer, value):
    """Only execute one equality assertion over a fixed call and literal string list."""
    from app.docker_sandbox import DockerSandboxRequest, run_docker_sandbox

    try:
        (stmt,) = ast.parse(answer.strip()).body
        if not isinstance(stmt, ast.Assert) or stmt.msg is not None:
            return "invalid"
        expr = stmt.test
        if (
            not isinstance(expr, ast.Compare)
            or len(expr.ops) != 1
            or not isinstance(expr.ops[0], ast.Eq)
        ):
            return "invalid"
        if ast.dump(expr.left) != ast.dump(
            ast.parse(f"tokenize({value!r})", mode="eval").body
        ):
            return "invalid"
        expected = ast.literal_eval(expr.comparators[0])
        if not isinstance(expected, list) or not all(type(x) is str for x in expected):
            return "invalid"
    except (ValueError, SyntaxError, TypeError):
        return "invalid"
    with TemporaryDirectory() as tmp:
        code = (
            pinned("backend/app/rag_terms.py")
            + f"\ndef test_answer():\n    assert tokenize({value!r}) == {expected!r}\n"
        )
        (Path(tmp) / "test_probe.py").write_text(code, encoding="utf-8")
        result = run_docker_sandbox(
            DockerSandboxRequest(
                workspace_path=tmp, command=["pytest", "-q"], approved=True
            )
        )
        if result.test_summary.get("passed") == 1 and result.exit_code == 0:
            return "passed"
        if result.test_summary.get("failed") == 1:
            return "failed"
        raise RuntimeError("Sandbox unavailable")


def jobs(stage):
    contexts = (
        {}
        if stage == "base"
        else json.loads((OUT / "prompts.json").read_text(encoding="utf-8"))
    )
    if stage != "qa":
        for mode in ["none"] if stage == "base" else ["triple"]:
            for i, value in enumerate(CASES):
                key = f"T{i + 1}"
                context = contexts[key][mode] if contexts else ""
                messages = [
                    dict(
                        role="system",
                        content="Write exactly one Python assert line. No explanation or fences.",
                    ),
                    dict(
                        role="user",
                        content=context
                        + f"\nTest tokenize({value!r}) == its exact expected list of strings. Use a literal list.",
                    ),
                ]
                for scale in [0, 1]:
                    yield key, mode, scale, messages, 48, value
    else:
        questions = {
            q["id"]: q
            for q in json.loads((OUT / "questions.json").read_text(encoding="utf-8"))
        }
        for key in PANEL:
            for mode in MODES:
                messages = [
                    dict(
                        role="system",
                        content="Answer from excerpts only. Return one identifier or integer followed by the supporting excerpt number, e.g. foo [1]. If unsupported, return NONE.",
                    ),
                    dict(
                        role="user",
                        content=contexts[key][mode] + "\n" + questions[key]["question"],
                    ),
                ]
                yield key, mode, 0, messages, 24, None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["base", "tests", "qa"])
    parser.add_argument(
        "--fresh", action="store_true", help="Replace the saved run for this stage"
    )
    args = parser.parse_args()
    dest = OUT / (args.stage + ".jsonl")
    old = {}
    if dest.exists() and not args.fresh:
        for line in dest.read_text(encoding="utf-8").splitlines():
            item = json.loads(line)
            old[item["id"], item["mode"], item["scale"]] = item
    with httpx.Client(base_url=SERVER, timeout=600, trust_env=False) as client:
        props = client.get("/props").json()
        adapter = client.get("/lora-adapters").json()[0]
        if (
            "qwen2.5-coder-7b-instruct-q4_k_m" not in props["model_path"].lower()
            or "forge-lora-v3" not in adapter["path"]
            or adapter["id"] != 0
            or props["default_generation_settings"]["n_ctx"] != 4096
        ):
            raise RuntimeError("Wrong Qwen server or adapter")
        if args.fresh:
            dest.write_text("", encoding="utf-8")
        for key, mode, scale, messages, limit, value in jobs(args.stage):
            digest = request_digest(messages, scale, limit)
            previous = old.get((key, mode, scale))
            if previous:
                if previous.get("request_sha256") != digest:
                    raise RuntimeError(
                        "Saved request changed. Use --fresh to rerun this stage."
                    )
                continue
            row = dict(
                id=key,
                mode=mode,
                scale=scale,
                request_sha256=digest,
                **generate(client, messages, scale, limit),
            )
            if value:
                row["test"] = run_test(row["output"], value)
            with dest.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row) + "\n")
            print(
                key,
                mode,
                scale,
                row["seconds"],
                row.get("test", row["output"][:50]),
                flush=True,
            )


def request_digest(messages, scale, limit):
    payload = [REV, SETTINGS, messages, scale, limit]
    return sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


if __name__ == "__main__":
    main()
