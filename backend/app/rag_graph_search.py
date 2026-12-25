"""Bounded traversal with chunk provenance for Graph RAG."""

from collections import deque
import re

from app.rag_terms import tokenize
from app.rag_index import VERSION


def seeds(graph, question, opened, limit):
    words = set(re.findall(r"[\w$./-]+", question.casefold()))
    words = {w.strip(".") for w in words}
    terms = set(tokenize(question))
    candidates = []
    for node, data in graph.nodes(data=True):
        if data["kind"] == "unresolved":
            continue
        path, name, _ = node
        label = name.rsplit(".", 1)[-1] or path.rsplit("/", 1)[-1]
        if name and name.casefold() in words:
            score = 6
        elif label.casefold() in words or (not name and path.casefold() in words):
            score = 5
        elif not name and path == opened:
            score = 4
        elif name and len(set(tokenize(label)) & terms) >= 2:
            score = 2
        else:
            continue
        candidates.append((score + int(path == opened), node))
    candidates.sort(key=lambda item: (-item[0], item[1]))
    return [n for score, n in candidates[:limit] if score == candidates[0][0]]


def traverse(graph, question="", opened=None, depth=2, max_nodes=30):
    if not 0 <= depth <= 5 or not 1 <= max_nodes <= 200:
        raise ValueError("Expected depth 0–5 and max_nodes 1–200")
    starts = seeds(graph, question, opened, max_nodes)
    distances = dict.fromkeys(starts, 0)
    queue = deque(starts)
    pending = {}
    while queue and len(distances) < max_nodes:
        node = queue.popleft()
        distance = distances[node] + 1
        if distance > depth:
            continue
        neighbors = set(graph.successors(node)) | set(graph.predecessors(node))
        for other in sorted(neighbors, key=lambda n: (graph.nodes[n]["kind"] != "test", n)):
            if other in distances:
                continue
            if graph.nodes[other]["kind"] == "unresolved":
                if len(pending) < max_nodes:
                    pending.setdefault(other, distance)
                continue
            distances[other] = distance
            queue.append(other)
            if len(distances) == max_nodes:
                break
    # Unknown targets are terminal and never displace resolved evidence.
    for node, distance in pending.items():
        if len(distances) == max_nodes:
            break
        distances[node] = distance
    return distances


def search(db, project_id, graph, question="", opened=None, depth=2, max_nodes=30, k=5):
    if not 1 <= k <= 100:
        raise ValueError("k must be between 1 and 100")
    distances = traverse(graph, question, opened, depth, max_nodes)
    ids = {n: i for i, n in enumerate(distances)}
    nodes = [
        dict(id=ids[n], path=n[0], symbol=n[1], line=n[2], kind=graph.nodes[n]["kind"], depth=d)
        for n, d in distances.items()
    ]
    edges = [
        dict(source=ids[u], target=ids[v], relation=key, **attrs)
        for u, v, key, attrs in graph.subgraph(distances).edges(keys=True, data=True)
    ]
    # Test callbacks may share an unnamed chunk. Fetch the passage covering the
    # declaration line, then deduplicate by the same IDs used in lexical/vector search.
    targets = [n for n in distances if n[2]]
    results = []
    if targets:
        rows = db.execute(
            """SELECT t.ord, c.* FROM unnest(%s::text[], %s::text[], %s::integer[])
               WITH ORDINALITY AS t(path, symbol, line, ord)
               CROSS JOIN LATERAL (
                   SELECT id, project_id, path, symbol, start_line, end_line, content
                   FROM forge.rag_chunks
                   WHERE project_id=%s AND version=%s AND path=t.path
                     AND (t.symbol='' OR t.line BETWEEN start_line AND end_line)
                   ORDER BY (symbol=t.symbol) DESC, start_line, id LIMIT 1
               ) c ORDER BY t.ord""",
            ([n[0] for n in targets], [n[1] for n in targets], [n[2] for n in targets], project_id, VERSION),
        )
        seen = set()
        for row in rows:
            node = targets[row.pop("ord") - 1]
            nodes[ids[node]]["chunk_id"] = row["id"]
            if row["id"] not in seen and len(results) < k:
                results.append(dict(row, score=1 / (1 + distances[node])))
                seen.add(row["id"])
    return {"nodes": nodes, "edges": edges, "results": results}
