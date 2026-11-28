"""Near-duplicate audit between train and validation/test, within and across agents.

MinHash (128 permutations) over word 5-gram shingles of the *user prompt* (normalised:
lower-case, whitespace collapsed), LSH with 32 bands x 4 rows to find candidates, then the
Jaccard similarity is estimated from the two signatures (share of equal minhashes, standard
error ~0.035 at 128 permutations). Pairs with estimated Jaccard >= THRESHOLD are reported.
Only signatures are kept in memory. Read-only: nothing in datasets/ is changed.

Usage: python scripts/near_dup_audit.py <datasets_dir> <out.json> [threshold]
"""
import json, re, sys, zlib
from collections import defaultdict
from pathlib import Path

import numpy as np

try:
    import psutil
    psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
except Exception:
    pass

DATA, OUT = Path(sys.argv[1]), Path(sys.argv[2])
THRESHOLD = float(sys.argv[3]) if len(sys.argv) > 3 else 0.8
AGENTS = sys.argv[4].split(",") if len(sys.argv) > 4 else ["debugging", "code-review", "code-analysis", "test-generation", "documentation", "devops"]
K, PERMS, BANDS = 5, 128, 32
ROWS = PERMS // BANDS
P = np.uint64((1 << 61) - 1)
rng = np.random.default_rng(20261107)
A = rng.integers(1, (1 << 61) - 1, PERMS, dtype=np.uint64)
B = rng.integers(0, (1 << 61) - 1, PERMS, dtype=np.uint64)


def shingles(text):
    words = re.sub(r"\s+", " ", text.lower()).strip().split(" ")
    if len(words) < K:
        return {" ".join(words)}
    return {" ".join(words[i:i + K]) for i in range(len(words) - K + 1)}


def signature(sh):
    x = np.fromiter((zlib.crc32(s.encode("utf-8")) for s in sh), dtype=np.uint64)
    # (a*x + b) mod p on 61-bit values; x < 2^32 and a < 2^61 overflow uint64, so reduce a first
    h = (np.outer(A % np.uint64(1 << 31), x) + B[:, None]) % P
    return h.min(axis=1)


def load(agent, split):
    path = DATA / agent / f"{split}.jsonl"
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    # some sources have no id: identify the record by its position in the split file
    return [(str(r["id"]) if r.get("id") is not None else f"{split}#{i}", r["messages"][1]["content"]) for i, r in enumerate(rows)]


train_index = defaultdict(list)       # (band, hash) -> [(agent, idx)]
train_sig = {}
for agent in AGENTS:
    for i, (_id, text) in enumerate(load(agent, "train")):
        sh = shingles(text)
        sig = signature(sh)
        train_sig[(agent, i)] = (sig, _id)
        for b in range(BANDS):
            train_index[(b, hash(sig[b * ROWS:(b + 1) * ROWS].tobytes()))].append((agent, i))
    print("indexed train", agent, flush=True)

report = {"method": f"MinHash {PERMS} perms, word {K}-gram shingles of the user prompt, LSH {BANDS}x{ROWS}, estimated Jaccard >= {THRESHOLD}",
          "agents": {}}
for agent in AGENTS:
    for split in ("validation", "test"):
        rows = load(agent, split)
        hits, cross = [], []
        for _id, text in rows:
            sh = shingles(text)
            sig = signature(sh)
            cands = set()
            for b in range(BANDS):
                cands.update(train_index.get((b, hash(sig[b * ROWS:(b + 1) * ROWS].tobytes())), []))
            best = None
            for key in cands:
                tsig, tid = train_sig[key]
                j = float(np.mean(sig == tsig))
                if j >= THRESHOLD and (best is None or j > best[0]):
                    best = (round(j, 3), key[0], tid)
            if best:
                (hits if best[1] == agent else cross).append({"id": _id, "jaccard": best[0], "train_agent": best[1], "train_id": best[2]})
        report["agents"].setdefault(agent, {})[split] = {
            "records": len(rows), "near_dup_same_agent": len(hits), "near_dup_other_agent": len(cross),
            "rate": round((len(hits) + len(cross)) / max(1, len(rows)), 4), "ids": [h["id"] for h in hits + cross], "examples": (hits + cross)[:20]}
        print(agent, split, len(rows), "near-dups:", len(hits), "cross:", len(cross), flush=True)
OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
