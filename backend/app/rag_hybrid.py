"""Reciprocal rank fusion over one consistent, project-scoped index refresh."""

import re

from app.rag_index import refresh

RRF_K = 60
POOL = 20
MIN_COSINE = 0.65
STOP_WORDS = set(
    "a an and are at by can do does for from how i in is it of on or that the this to was what when "
    "where which who why with you le la les de du des est et où un une dans qui que comment "
    "فين شنو واش كيفاش اللي ديال".split()
)


def lexical_query(question):
    words = re.findall(r"[\w$./:{}-]+", question)
    if len(words) == 1:
        return question  # A standalone identifier may also be a common word.
    return " ".join(w for w in words if w.casefold() not in STOP_WORDS)


def fuse(project_id, rankings, sources):
    """One vote per engine and chunk. Merge intersecting spans using the original snapshot."""
    hits = {}
    for engine, rows in rankings.items():
        seen = set()
        for row in rows:
            if row["project_id"] != project_id or row["id"] in seen:
                continue
            seen.add(row["id"])
            hit = hits.setdefault(row["id"], dict(row, ranks={}, score=0.0))
            hit["ranks"][engine] = len(seen)
            hit["score"] += 1 / (RRF_K + len(seen))

    groups = []
    for hit in sorted(hits.values(), key=lambda h: (h["path"], h["start_line"], h["id"])):
        if groups and groups[-1]["path"] == hit["path"] and groups[-1]["end_line"] >= hit["start_line"]:
            span = groups[-1]
            span["end_line"] = max(span["end_line"], hit["end_line"])
            span["score"] = max(span["score"], hit["score"])
        else:
            span = {key: hit[key] for key in ("path", "start_line", "end_line", "score", "content")}
            span.update(project_id=project_id, chunks=[])
            groups.append(span)
        span["chunks"].append({key: hit[key] for key in ("id", "symbol", "start_line", "end_line", "ranks")})
    for span in groups:
        if len(span["chunks"]) > 1:
            lines = sources[span["path"]].decode().split("\n")
            span["content"] = "\n".join(lines[span["start_line"] - 1 : span["end_line"]])
    return sorted(groups, key=lambda g: (-g["score"], g["path"], g["start_line"]))


def retrieve(db, project_id, question, *, opened=None, depth=2, max_nodes=30, k=5, paths=None):
    if not question.strip() or not 1 <= k <= 100 or not 0 <= depth <= 5 or not 1 <= max_nodes <= 200:
        raise ValueError("Invalid hybrid search parameters")
    limit = max(POOL, k)
    keywords = lexical_query(question)
    sources = {}
    rankings = {}
    states = {}

    def collect(path, text):
        sources[path] = text.encode()

    def graph():
        from app.rag_graph import GraphBuilder
        from app.rag_graph_search import search

        builder = GraphBuilder()
        for path, source in sources.items():
            builder.add_source(path, source.decode())
        return search(db, project_id, builder.finish(), keywords, opened, depth, max_nodes, limit)["results"]

    def lexical():
        from app.rag_bm25 import search

        return search(db, project_id, keywords, limit, paths) if keywords else []

    def vector():
        from app.rag_vector import LocalEncoder, embed_project, search

        encoder = LocalEncoder()
        stats["embedded"] = embed_project(db, project_id, encoder, paths)
        return [r for r in search(db, project_id, encoder, question, limit, paths) if r["score"] >= MIN_COSINE]

    # The project row stays locked through retrieval. Each engine gets a savepoint
    # so even a failed SQL statement cannot abort the other searches.
    with db.transaction():
        stats = refresh(db, project_id, on_source=collect, paths=paths)
        for name, run in (("vector", vector), ("bm25", lexical), ("graph", graph)):
            try:
                with db.transaction():
                    rows = run()
            except Exception as exc:
                states[name] = {"status": "failed", "error": type(exc).__name__}
                if name == "vector":
                    stats.pop("embedded", None)
                continue
            states[name] = {"status": "ok" if rows else "empty", "hits": len(rows)}
            rankings[name] = rows

    spans = fuse(project_id, rankings, sources)[:k]
    from hashlib import sha256
    for span in spans:
        span["digest"] = sha256(sources[span["path"]]).hexdigest()
    return dict(index=stats, engines=states, results=spans, mode=mode_for(spans))


def mode_for(spans):
    engines = {engine for span in spans for chunk in span["chunks"] for engine in chunk["ranks"]}
    return "+".join(sorted(engines)) or "none"
