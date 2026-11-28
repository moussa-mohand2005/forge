"""Build a balanced training sampling plan across the six agents.

Balances the TRAIN split only (validation/test stay per-agent and untouched).
Method: cap each agent, then weight by sqrt(effective_size) so the giant agents
stop dominating and the small ones are not drowned. The trainer samples each
agent at its `mix_fraction`, drawing from that agent's own train.jsonl, using at
most `cap` distinct examples (seeded). No data files are modified.

Run:  python datasets/make_sampling_plan.py
Out:  datasets/sampling-plan.json
"""
from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SEED = 20261107
AGENTS = ["debugging", "code-review", "code-analysis", "test-generation", "documentation", "devops"]

# Per-agent cap on distinct TRAIN examples. The two giants are capped so they do
# not dominate; code-analysis is capped low because its labels are weak (generic
# detection answers, often "unknown CWE") and should not steer the model much
# until its mapping/source is improved.
CAPS = {
    "code-review": 25000,
    "devops": 25000,
    "code-analysis": 5000,   # quality-pending: weak labels
    # others: no cap (use all)
}
CAP_REASON = {
    "code-review": "capped: very large; avoid domination",
    "devops": "capped: large; avoid domination",
    "code-analysis": "capped low: weak/generic labels, quality pending",
}


def count_train(agent: str) -> int:
    f = ROOT / agent / "train.jsonl"
    if not f.is_file():
        return 0
    return sum(1 for line in f.read_text(encoding="utf-8").split("\n") if line.strip())


def main() -> int:
    rows = {}
    for a in AGENTS:
        n = count_train(a)
        cap = CAPS.get(a)
        eff = min(n, cap) if cap else n
        rows[a] = {"train_total": n, "cap": cap, "effective": eff,
                   "sqrt_weight": round(math.sqrt(eff), 3)}

    total_w = sum(r["sqrt_weight"] for r in rows.values()) or 1.0
    for a, r in rows.items():
        r["mix_fraction"] = round(r["sqrt_weight"] / total_w, 4)
        if a in CAP_REASON:
            r["note"] = CAP_REASON[a]

    plan = {
        "method": "per-agent cap, then sqrt(effective_size) mixing weights",
        "balances": "train split only; validation/test are per-agent and untouched",
        "seed": SEED,
        "agents": rows,
        "how_to_use": ("For each training step/epoch draw examples per agent in proportion to "
                       "mix_fraction, taking at most `cap` distinct examples per agent (shuffle "
                       "with SEED). Do not duplicate small agents heavily; prefer weighting."),
        "notes": [
            "Decontaminate against each agent's test split and public benchmarks before training.",
            "Verify source licenses before the final run.",
            "code-analysis is included at low weight pending a better-labelled source.",
        ],
    }
    (ROOT / "sampling-plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"{'agent':<16}{'train':>8}{'cap':>8}{'eff':>8}{'mix%':>8}")
    print("-" * 48)
    for a in AGENTS:
        r = rows[a]
        print(f"{a:<16}{r['train_total']:>8}{str(r['cap'] or '-'):>8}{r['effective']:>8}{r['mix_fraction']*100:>7.1f}%")
    print(f"\nwrote {ROOT/'sampling-plan.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
