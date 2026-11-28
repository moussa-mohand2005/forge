"""Run one local GGUF model (served by llama-server) on the frozen agent test samples.

Same protocol for every model so they can be compared fairly:
- the first N items of each agent's seeded test sample (seed 20261107, the order used by
  datasets/baseline-eval.ipynb, so items are a subset of the baseline's 50);
- system + user messages from the dataset, temperature 0, seed 17, the same max_tokens;
- every answer is saved with finish_reason (stop / length = truncated), timings and errors.

Output: <out>/<label>/<agent>-predictions.jsonl (same fields as the Kaggle eval zips) and
<out>/<label>/report.json. Static checks: scripts/compare_tuned_eval.py functions.

Usage: python scripts/compare_models_agents.py --url http://127.0.0.1:8086 --label phi4mini-q4 \
         --n 10 --max-tokens 256 --out docs/section2-qwen-phi-20261123
"""
import argparse, json, random, re, shutil, sys, time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from compare_tuned_eval import static_checks, says_vulnerable  # noqa: E402

AGENTS = ["debugging", "code-review", "code-analysis", "test-generation", "documentation", "devops"]
SEED = 20261107


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip().lower()


def token_f1(pred, gold):
    p, g = norm(pred).split(), norm(gold).split()
    if not p or not g:
        return 0.0
    counts = {}
    for t in p:
        counts[t] = counts.get(t, 0) + 1
    overlap = 0
    for t in g:
        if counts.get(t, 0) > 0:
            counts[t] -= 1
            overlap += 1
    if not overlap:
        return 0.0
    prec, rec = overlap / len(p), overlap / len(g)
    return 2 * prec * rec / (prec + rec)


def sample(agent, n):
    rows = [json.loads(l) for l in (ROOT / "datasets" / agent / "test.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    random.Random(SEED).shuffle(rows)
    return rows[:n]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--max-tokens", type=int, default=256)
    ap.add_argument("--timeout", type=float, default=900)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--agents", default=",".join(AGENTS))
    args = ap.parse_args()
    out = args.out / args.label
    out.mkdir(parents=True, exist_ok=True)
    bash = shutil.which("bash")
    labels = {}
    report = {"label": args.label, "url": args.url, "n_per_agent": args.n, "max_tokens": args.max_tokens,
              "decoding": {"temperature": 0, "seed": 17}, "agents": {}}
    with httpx.Client(base_url=args.url, timeout=args.timeout, trust_env=False) as client:
        report["server_models"] = client.get("/v1/models").json()
        for agent in args.agents.split(","):
            path = out / f"{agent}-predictions.jsonl"
            # Resume: keep only completed answers (an error row, e.g. server stopped, is retried).
            done = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()] if path.exists() else []
            done = [d for d in done if d.get("finish_reason") != "error" and "pos" in d][:args.n]
            path.write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in done), encoding="utf-8")
            preds = list(done)
            have = {d["pos"] for d in done}
            for pos, r in enumerate(sample(agent, args.n)):
                if pos in have:
                    continue
                try:
                    client.get("/health").raise_for_status()
                except httpx.HTTPError:
                    sys.exit(f"llama-server at {args.url} is not reachable; stopping so no error rows are recorded")
                payload = {"messages": r["messages"][:2], "temperature": 0, "seed": 17,
                           "max_tokens": args.max_tokens, "stream": False}
                t0 = time.perf_counter()
                row = {"pos": pos, "id": r.get("id"), "gold": r["messages"][2]["content"]}
                try:
                    resp = client.post("/v1/chat/completions", json=payload)
                    resp.raise_for_status()
                    data = resp.json()
                    choice = data["choices"][0]
                    row.update(prediction=choice["message"]["content"] or "", finish_reason=choice.get("finish_reason"),
                               usage=data.get("usage"), timings={k: data.get("timings", {}).get(k) for k in
                                                                ("prompt_per_second", "predicted_per_second", "predicted_n")})
                except (httpx.HTTPError, KeyError, ValueError) as error:
                    row.update(prediction="", finish_reason="error", error=type(error).__name__)
                row["seconds"] = round(time.perf_counter() - t0, 1)
                row["token_f1"] = round(token_f1(row["prediction"], row["gold"]), 4)
                row["exact_match"] = float(norm(row["prediction"]) == norm(row["gold"]))
                if "label" in r:
                    row["label"] = r["label"]
                preds.append(row)
                with path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                print(f"{args.label} {agent} {len(preds)}/{args.n} {row['finish_reason']} {row['seconds']}s F1={row['token_f1']}", flush=True)
            n = len(preds)
            summary = {"n": n,
                       "token_f1": round(sum(p["token_f1"] for p in preds) / n, 4),
                       "exact_match": round(sum(p["exact_match"] for p in preds) / n, 4),
                       "truncated": sum(p["finish_reason"] == "length" for p in preds),
                       "errors": sum(p["finish_reason"] == "error" for p in preds),
                       "mean_seconds": round(sum(p["seconds"] for p in preds) / n, 1),
                       "static": static_checks(agent, preds, bash)}
            if agent == "code-analysis" and all("label" in p for p in preds):
                c = {"tp": 0, "fn": 0, "fp": 0, "tn": 0}
                for p in preds:
                    h = says_vulnerable(p["prediction"])
                    c[("tp" if h else "fn") if p["label"] else ("fp" if h else "tn")] += 1
                summary["vulnerability_detection"] = c
            report["agents"][agent] = summary
            (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
