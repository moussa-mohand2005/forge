import asyncio
import os
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from app.context_selection import select_retrieved_context
from app.rag_hybrid import fuse, retrieve, lexical_query
from app.schemas import ChatRequest


def hit(key, start=1, end=1, path="app.py", project=1):
    return dict(
        project_id=project,
        id=key,
        path=path,
        start_line=start,
        end_line=end,
        content="code",
        symbol="fn",
        score=1000,
    )


def test_one_vote_per_engine_and_project_with_overlapping_lines():
    a, b, c = hit(1, 1, 2), hit(2, 2, 3), hit(3, path="other.py")
    spans = fuse(
        1,
        {"vector": [a, a, c], "bm25": [b, a], "graph": [hit(1, project=2), a]},
        {"app.py": b"one\ntwo\nthree\nfour"},
    )
    assert len(spans) == 2
    assert spans[0]["score"] == pytest.approx(2 / 61 + 1 / 62)
    assert spans[0]["content"] == "one\ntwo\nthree"
    assert [c["id"] for c in spans[0]["chunks"]] == [1, 2]
    assert spans[1]["score"] == pytest.approx(1 / 62)


def test_unrelated_question():
    assert (
        lexical_query("Where is the lunar eclipse ephemeris calculated?")
        == "lunar eclipse ephemeris calculated"
    )
    assert fuse(1, {"vector": [], "graph": []}, {}) == []


def prepare(spans, offline=False):
    def server(request):
        if offline:
            raise httpx.ConnectError("offline")
        if request.url.path == "/props":
            return httpx.Response(200, json={"default_generation_settings": {"n_ctx": 1000}})
        if request.url.path == "/apply-template":
            return httpx.Response(200, json={"prompt": request.content.decode()})
        size = 350 + 300 * request.content.count(b"rrf:")
        return httpx.Response(200, json={"tokens": [1] * size})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            return await select_retrieved_context(
                ChatRequest(message="question"), spans, client, "http://local", answer_tokens=300
            )

    return asyncio.run(run())


def test_real_template_budget_contract_and_modes():
    spans = fuse(1, {"graph": [hit(1)], "bm25": [hit(2, 3, 4)]}, {})
    out = prepare(spans)
    assert out["budget"]["input_tokens"] == 650
    assert out["budget"]["answer_tokens"] == 300
    assert len(out["context_files"]) == 1
    assert out["mode"] == "graph"
    assert prepare([])["status"] == "no_evidence"
    offline = prepare(spans, offline=True)
    assert offline["status"] == "tokenizer_unavailable"
    assert offline["context_files"] == [] and offline["mode"] == "none"


@pytest.mark.skipif(os.getenv("FORGE_TEST_INDEX") != "1", reason="requires local Forge PostgreSQL")
def test_sql_failure_rolls_back_only_failed_engine(tmp_path, monkeypatch):
    from dotenv import load_dotenv
    from app.database import database
    from app import rag_vector, rag_bm25, rag_graph_search

    load_dotenv(Path(__file__).parents[1] / ".env")
    project = uuid4()
    (tmp_path / "lib.py").write_text("def calculate(): pass")
    with database() as db, db.transaction(force_rollback=True):
        db.execute(
            "INSERT INTO forge.projects(id,path,name) VALUES (%s,%s,'fixture')", (project, str(tmp_path))
        )

        def fail(*args):
            db.execute("SELECT 1/0")

        monkeypatch.setattr(rag_vector, "LocalEncoder", fail)
        result = retrieve(db, project, "calculate")
        assert result["engines"]["vector"]["status"] == "failed"
        assert result["mode"] == "bm25+graph"
        assert len(result["results"]) == 1
        monkeypatch.setattr(rag_bm25, "search", fail)
        monkeypatch.setattr(rag_graph_search, "search", fail)
        empty = retrieve(db, project, "calculate")
        assert empty["mode"] == "none" and not empty["results"]
        assert all(state["status"] == "failed" for state in empty["engines"].values())
