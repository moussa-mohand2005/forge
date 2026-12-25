from unittest.mock import ANY, Mock
from uuid import uuid4

import pytest

from app.rag_bm25 import search, tokenize
from app.rag_index import VERSION


def test_identifiers():
    assert tokenize("generateTests") == ["generatetests", "generate", "tests"]
    assert tokenize("generate_tests") == ["generate_tests", "generate", "tests"]
    assert tokenize("HTTPServer") == ["httpserver", "http", "server"]


@pytest.fixture
def snapshot():
    project = uuid4()
    db = Mock()
    db.execute.return_value.fetchall.return_value = [
        dict(id=1, path="billing/routes.py", symbol="generateTests",
             content='@app.get("/api/invoices/{id}")\ndef generateTests(): pass'),
        dict(id=2, path="shipping/routes.py", symbol="generateTests",
             content='def generateTests(): raise ValueError("Parcel quota exceeded")'),
        dict(id=3, path="src/worker.ts", symbol="RareQueueAdapter",
             content="class RareQueueAdapter { generate_tests() {} }"),
    ]
    return db, project


def test_duplicate_names(snapshot):
    db, project = snapshot
    hits = search(db, project, "generateTests", 2)
    db.execute.assert_called_once_with(ANY, (project, VERSION, None, None))
    assert {hit["path"] for hit in hits} == {"billing/routes.py", "shipping/routes.py"}
    assert all(hit["symbol"] == "generateTests" for hit in hits)
    assert search(db, project, "shipping generateTests", 1)[0]["id"] == 2


@pytest.mark.parametrize("question,expected", [
    ("RareQueueAdapter", 3),
    ("worker.ts", 3),
    ("/api/invoices/{id}", 1),
    ("Parcel quota exceeded", 2),
])
def test_source_fields(snapshot, question, expected):
    best, = search(*snapshot, question, 1)
    assert best["id"] == expected
    assert best["score"] > 0


def test_empty_and_no_match(snapshot):
    assert search(*snapshot, "quasar nebula?") == []
    assert search(*snapshot, "???") == []
    rows = snapshot[0].execute.return_value.fetchall.return_value
    del rows[1:]
    assert search(*snapshot, "generateTests")[0]["id"] == 1
    rows.clear()
    assert search(*snapshot, "generateTests") == []
