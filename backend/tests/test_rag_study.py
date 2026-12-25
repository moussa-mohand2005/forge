"""Offline checks for the published RAG evaluation, without GPU or database."""

import importlib.util
import json
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[2] / "scripts/score_rag.py"
spec = importlib.util.spec_from_file_location("score_rag", path)
study = importlib.util.module_from_spec(spec)
spec.loader.exec_module(study)


def test_credit_once_and_respect_packing():
    gold = [
        dict(path="example.py", start=4, end=6),
        dict(path="example.py", start=19, end=20),
    ]
    hits = [
        ["other.py", 1, 100],
        ["example.py", 6, 9],
        ["example.py", 4, 6],
        ["example.py", 10, 13],
        ["example.py", 15, 18],
        ["example.py", 19, 21],
    ]
    assert study.metrics(gold, hits, 1) == dict(
        r5=0.5, r10=1, packed=0, p5=0.2, mrr=0.5
    )
    assert study.metrics(gold, [], 0) == dict(r5=0, r10=0, packed=0, p5=0, mrr=0)


def test_correct_guess_is_distinct_from_supported_answer():
    q = dict(answer="60", gold=[dict(path="x", start=7, end=7)])
    row = dict(used=1, hits=[["x", 5, 7], ["x", 7, 10]])
    assert study.answer(q, row, "60 [1]")["grounded"]
    guess = study.answer(q, row, "60 [2]")
    assert guess["correct"] and not guess["grounded"]
    assert not study.answer(q, row, "NONE")["wrongClaim"]
    missing = dict(answer="NONE", gold=[])
    assert study.answer(missing, row, "NONE")["correct"]
    assert study.answer(missing, row, "60 [1]")["wrongClaim"]


def test_reject_duplicate_measurements():
    r = dict(id="one", mode="vector")
    with pytest.raises(ValueError):
        study.keyed([r, r], {("one", "vector")})


def test_published_summary_matches_raw_results():
    assert study.build() == json.loads(study.SUMMARY.read_text(encoding="utf-8"))


def test_saved_requests_match_prompts(monkeypatch):
    monkeypatch.syspath_prepend(str(path.parent))
    import rag_generation as generation

    for stage in ("base", "tests", "qa"):
        expected = {
            (key, mode, scale): generation.request_digest(messages, scale, limit)
            for key, mode, scale, messages, limit, _ in generation.jobs(stage)
        }
        assert expected == {
            (row["id"], row["mode"], row["scale"]): row["request_sha256"]
            for row in study.lines(stage + ".jsonl")
        }
