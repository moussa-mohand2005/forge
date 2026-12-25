"""Check the raw CPU experiment and print metrics without running a model."""
import json
import math
import re
import sys
from pathlib import Path
from statistics import median

from measure_cpu_batches import CASES, summarize


def check(data):
    runs = data["runs"]
    orders = [[1, 2, 4], [2, 4, 1], [4, 1, 2]]
    if [[r["pl"] for r in run] for run in runs] != orders:
        raise ValueError("Missing or misordered batch trial")
    for run in runs:
        for r in run:
            if (r["pp"], r["tg"], r["is_pp_shared"], r["n_gpu_layers"], r["n_threads"]) != (32, 8, 0, 0, 4):
                raise ValueError("Batch settings changed")
            if not math.isclose(r["speed_tg"] * r["t_tg"], 8 * r["pl"], rel_tol=0.001):
                raise ValueError("Aggregate throughput inconsistent with generated tokens")
    stats = summarize(runs)
    if {str(k): v for k, v in stats.items()} != data["medians"]:
        raise ValueError("Stored medians disagree with raw timings")
    cases = data["cases"]
    for r, (code, options, key) in zip(cases, CASES, strict=True):
        if code not in r["prompt"] or options not in r["prompt"] or r["expected"] != key:
            raise ValueError("Unexpected prompt or key")
        if r["correct"] != (r["answer"].strip() == key):
            raise ValueError("Scoring mismatch")
    print(data["model"])
    for n, row in stats.items():
        rates = [r["speed_tg"] for run in runs for r in run if r["pl"] == n]
        print(n, *(round(v, 3) for v in row.values()), "range", round(min(rates), 2), round(max(rates), 2))
    labels = [re.match(r"^([ABC])(?:\b|$)", r["answer"]) for r in cases]
    print("strict", sum(r["correct"] for r in cases),
          "leading label", sum(bool(m and m[1] == r["expected"]) for m, r in zip(labels, cases)))
    print("median wall and CPU seconds", *(round(median(r[k] for r in cases), 3) for k in ("wall_s", "cpu_s")),
          "max sampled RSS MiB", round(max(r["rss_bytes"] for r in cases) / 2**20, 1))
    print("total input/output", *(sum(r["tokens"][k] for r in cases) for k in ("prompt_tokens", "completion_tokens")))


if __name__ == "__main__":
    files = sorted(Path(sys.argv[1]).glob("*.json"))
    if not files:
        raise SystemExit("No JSON results found")
    for path in files:
        check(json.loads(path.read_text(encoding="utf8")))
