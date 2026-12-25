"""Lexical search within a single saved project snapshot."""
import heapq
from uuid import UUID

from rank_bm25 import BM25Plus

from app.rag_index import VERSION
from app.rag_terms import tokenize


def document(row):
    # Keep the basename searchable even when the path contains directories.
    path = row["path"]
    filename = path.rsplit("/", 1)[-1]
    return (tokenize(path) + [filename.casefold()] + 2 * tokenize(row["symbol"])
            + tokenize(row["content"]))


def search(db, project_id: UUID, question: str, k: int = 5, paths=None):
    if type(k) is not int or not 1 <= k <= 100:
        raise ValueError("k must be an integer between 1 and 100")
    if not isinstance(question, str) or not question.strip():
        raise ValueError("A question is required")
    terms = list(dict.fromkeys(tokenize(question)))
    if not terms:
        return []
    if len(terms) > 256:
        raise ValueError("Too many search terms")
    rows = db.execute(
        """SELECT id, project_id, path, symbol, start_line, end_line, content
           FROM forge.rag_chunks WHERE project_id=%s AND version=%s AND (%s::text[] IS NULL OR path=ANY(%s)) ORDER BY id""",
        (project_id, VERSION, paths, paths),
    ).fetchall()
    if not rows:
        return []
    # Positive IDF even in a one-document repository. Zero baseline for absent terms.
    index = BM25Plus([document(row) for row in rows], delta=0)
    scores = index.get_scores(terms)
    best = heapq.nlargest(k, (i for i, score in enumerate(scores) if score > 0), key=scores.__getitem__)
    return [dict(rows[i], score=float(scores[i])) for i in best]
