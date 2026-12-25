"""Recompute the published comparison offline with Python's standard library."""

from hashlib import sha256
import json
from pathlib import Path
import re
from random import Random
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "benchmarks/rag-study"
SUMMARY = ROOT / "frontend/src/ragStudy.json"
LABELS = {
    "none": "No retrieval",
    "selector": "Context selector",
    "bm25": "BM25",
    "vector": "Vector",
    "graph": "Graph",
    "pair": "Vector + BM25",
    "triple": "All three (RRF)",
}


def read(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def lines(name):
    return [
        json.loads(line)
        for line in (DATA / name).read_text(encoding="utf-8").splitlines()
    ]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def keyed(rows, expected):
    result = {(r["id"], r["mode"]): r for r in rows}
    require(
        len(result) == len(rows) and result.keys() == expected,
        "Incomplete or duplicate run",
    )
    return result


def matches(hit, gold):
    path, first, last = hit
    return path == gold["path"] and first <= gold["end"] and last >= gold["start"]


def metrics(gold, hits, used):
    """Macro scores. Each annotation has one first relevant rank."""
    first = [
        next((i for i, h in enumerate(hits[:10], 1) if matches(h, g)), 11) for g in gold
    ]

    def recall(k):
        return sum(r <= k for r in first) / len(first)

    return dict(
        r5=recall(5),
        r10=recall(10),
        packed=recall(used),
        p5=len({r for r in first if r <= 5}) / 5,
        mrr=1 / min(first) if min(first) <= 10 else 0,
    )


def answer(q, row, text):
    text = text.strip()
    abstained = text == "NONE"
    cited = re.findall(r"\[(\d+)\]", text)
    value = re.sub(r"\s*\[\d+\]", "", text).strip()
    correct = abstained if not q["gold"] else value == q["answer"]
    valid = sum(
        1
        for i in cited
        if 1 <= int(i) <= row["used"]
        and any(matches(row["hits"][int(i) - 1], g) for g in q["gold"])
    )
    return dict(
        correct=correct,
        abstained=abstained,
        wrongClaim=not correct and not abstained,
        citations=len(cited),
        valid=valid,
        grounded=correct and valid > 0,
    )


def ranking_summary(questions, rankings):
    out = []
    for mode, label in LABELS.items():
        scores, times, tokens = [], [], []
        empty = 0
        for q in questions:
            row = rankings[q["id"], mode]
            hits = row["hits"]
            require(
                0 <= row["used"] <= min(3, len(hits))
                and len(hits) <= 10
                and 0 <= row["tokens"] <= 320,
                "Bad passage count or budget",
            )
            times.append(row["ms"])
            tokens.append(row["tokens"])
            if q["gold"]:
                scores.append(metrics(q["gold"], hits, row["used"]))
            else:
                empty += not hits
        out.append(
            dict(
                mode=mode,
                label=label,
                empty=empty,
                ms=round(median(times), 2),
                tokens=round(mean(tokens), 1),
                **{key: round(mean(s[key] for s in scores), 8) for key in scores[0]},
            )
        )
    return out


def contrasts(test, rankings):
    """Resample paired questions, keeping each question's evidence together."""
    pairs = []
    for q in test.values():
        if q["gold"]:

            def score(mode):
                row = rankings[q["id"], mode]
                return metrics(q["gold"], row["hits"], row["used"])

            pairs.append((score("triple"), score("pair")))
    result = {}
    for field in ("r5", "packed"):
        rng = Random(42)
        delta = [a[field] - b[field] for a, b in pairs]
        samples = sorted(
            sum(rng.choices(delta, k=len(delta))) / len(delta) for _ in range(5000)
        )
        result[field] = [
            round(v * 100, 2) for v in (mean(delta), samples[125], samples[4874])
        ]
    return result


def build():
    index = read("index.json")
    source = (DATA / "questions.json").read_text(encoding="utf-8")
    require(
        sha256(source.encode()).hexdigest() == index["questions_sha256"],
        "Question set changed",
    )
    all_q = json.loads(source)
    test = {q["id"]: q for q in all_q if q["split"] == "test"}
    require(
        len(all_q) == 100
        and len(test) == 90
        and sum(bool(q["gold"]) for q in test.values()) == 82,
        "Unexpected split",
    )
    rankings = keyed(
        lines("rankings.jsonl"), {(q["id"], m) for q in all_q for m in LABELS}
    )
    require(len(rankings) == 700, "Question IDs must be unique")
    rows = ranking_summary(test.values(), rankings)
    groups = {
        kind: [q for q in test.values() if q["kind"] == kind]
        for kind in ("name", "meaning", "link")
    }
    groups["outsideOpenFile"] = [
        q
        for q in test.values()
        if q["gold"] and all(g["path"] != q["opened"] for g in q["gold"])
    ]
    breakdown = {
        kind: dict(
            n=len(group),
            r5={s["mode"]: s["r5"] for s in ranking_summary(group, rankings)},
        )
        for kind, group in groups.items()
    }
    panel = ["S11", "S16", "F11", "F16", "F60"]
    qa = keyed(lines("qa.jsonl"), {(key, m) for key in panel for m in LABELS})
    prompts = read("prompts.json")
    for row in rows:
        mode = row["mode"]
        scores = []
        for key in panel:
            raw = qa[key, mode]
            rank = rankings[key, mode]
            require(raw["scale"] == 0, "QA adapter enabled")
            headers = re.findall(
                r"^\[\d+\] (.+) L(\d+)-(\d+)$", prompts[key][mode], re.M
            )
            require(
                [[p, int(a), int(b)] for p, a, b in headers]
                == rank["hits"][: rank["used"]],
                "Stale prompt",
            )
            scores.append(answer(test[key], rank, raw["output"]))
        row["qa"] = {k: sum(s[k] for s in scores) for k in scores[0]}
        row["qa"]["negativeAbstained"] = scores[-1]["abstained"]
    tests = lines("base.jsonl") + lines("tests.jsonl")
    expected = {
        (key, m, s) for key in ("T1", "T2") for m in ("none", "triple") for s in (0, 1)
    }
    require(
        len(tests) == 8
        and {(r["id"], r["mode"], r["scale"]) for r in tests} == expected,
        "Incomplete factorial",
    )
    cells = []
    for mode in ("none", "triple"):
        for scale in (0, 1):
            values = [
                r["test"] for r in tests if (r["mode"], r["scale"]) == (mode, scale)
            ]
            require(
                set(values) <= {"passed", "invalid", "failed"},
                "Unknown sandbox outcome",
            )
            cells.append(
                dict(
                    mode=mode,
                    scale=scale,
                    passed=values.count("passed"),
                    invalid=values.count("invalid"),
                )
            )
    memory = read("memory.json")
    return dict(
        revision=index["revision"],
        rows=rows,
        tests=cells,
        delta=contrasts(test, rankings),
        breakdown=breakdown,
        peakMiB={k: round(v["peak_rss"] / 2**20, 1) for k, v in memory.items()},
        indexes=[
            dict(
                name=k,
                **{
                    f: index[k][f]
                    for f in ("chunks", "build_ms", "update_ms", "row_bytes")
                },
            )
            for k in ("sample", "forge")
        ],
    )


if __name__ == "__main__":
    SUMMARY.write_text(json.dumps(build(), indent=2) + "\n", encoding="utf-8")
