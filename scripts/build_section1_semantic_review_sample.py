"""Regenerate a deterministic, split-aware semantic review pack from the candidate."""
from __future__ import annotations

import json
import random
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = ROOT / "datasets" / "training-candidate-assembled-20261118"
OUT = ROOT / "docs" / "section1-audit-20261117" / "semantic-review-sample.jsonl"
SEED = 20261125
AGENTS = ("debugging", "code-review", "code-analysis", "test-generation", "documentation", "devops")


def main() -> None:
    rng = random.Random(SEED)
    sample = []
    for agent in AGENTS:
        for split in ("train", "validation", "test"):
            path = CANDIDATE / agent / f"{split}.jsonl"
            if not path.is_file():
                continue
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
            buckets = defaultdict(list)
            if agent == "code-analysis":
                for i, row in enumerate(rows):
                    buckets[f"target-{row['target']}"].append((i, row))
                strata = ("target-0", "target-1")
                per_stratum = 8
            else:
                buckets["all"] = list(enumerate(rows))
                strata = ("all",)
                per_stratum = 8
            for stratum in strata:
                bucket = buckets[stratum]
                chosen = sorted(rng.sample(bucket, min(per_stratum, len(bucket))), key=lambda item: item[0])
                for index, row in chosen:
                    sample.append({"agent": agent, "split": split, "stratum": stratum,
                                   "line": index + 1, "record": row,
                                   "review": {"input_matches_task": None,
                                              "answer_supported_and_correct": None,
                                              "unsafe_or_hallucinated": None,
                                              "decision": "pending", "notes": ""}})
    with OUT.open("w", encoding="utf-8", newline="\n") as stream:
        for row in sample:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps({"rows": len(sample), "agents": len(AGENTS),
                      "review_flags": "all pending", "output": str(OUT)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
