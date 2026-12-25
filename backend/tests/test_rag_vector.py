import os
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest

from app.rag_index import refresh
from app.rag_vector import embed_project, search


class Encoder:
    def encode(self, texts, *, query=False):
        assert query == (texts == ["question"])
        return np.array([[1, 0] + [0] * 382 if query or "alpha" in text else [0, 1] + [0] * 382
                         for text in texts], dtype=np.float32)


@pytest.mark.parametrize("question,k", [(" ", 5), ("question", 0), ("question", 101)])
def test_invalid_search(question, k):
    with pytest.raises(ValueError):
        search(None, uuid4(), Encoder(), question, k)


@pytest.mark.skipif(os.getenv("FORGE_TEST_INDEX") != "1", reason="requires local Forge and pgvector")
def test_vector_isolation_and_refresh(tmp_path):
    from dotenv import load_dotenv
    from app.database import database

    load_dotenv(Path(__file__).parents[1] / ".env")
    first, second = uuid4(), uuid4()
    encoder = Encoder()
    with database() as db, db.transaction(force_rollback=True):
        for project, text in [(first, "# beta\n# alpha"), (second, "# beta")]:
            folder = tmp_path / str(project)
            folder.mkdir()
            (folder / "test.md").write_text(text)
            db.execute("INSERT INTO forge.projects(id,path,name) VALUES (%s,%s,'fixture')", (project, str(folder)))
            refresh(db, project)
            assert embed_project(db, project, encoder) == len(text.splitlines())
            assert embed_project(db, project, encoder) == 0
        best, = search(db, first, encoder, "question", 1)
        assert (best["symbol"], best["score"], best["start_line"]) == ("alpha", 1, 2)
        other, = search(db, second, encoder, "question")
        assert other["project_id"] == second and other["score"] == 0
        (tmp_path / str(first) / "test.md").write_text("# beta\n# gamma")
        refresh(db, first)
        assert embed_project(db, first, encoder) == 1
        assert not db.execute("SELECT 1 FROM forge.rag_vectors WHERE chunk_id=%s", (best["id"],)).fetchone()
        assert all(hit["score"] == 0 for hit in search(db, first, encoder, "question"))
