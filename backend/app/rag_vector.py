"""Project-scoped, exact cosine retrieval over local Forge snapshots."""
from uuid import UUID

from pgvector import Vector

from app.errors import SafeAPIError
from app.rag_embeddings import MODEL_ID, REVISION, LocalEncoder
from app.rag_index import VERSION

ENCODER = f"{MODEL_ID}@{REVISION}:int8-cls-content-v1"


def embed_project(db, project_id: UUID, encoder: LocalEncoder, paths=None, progress=None) -> int:
    """Encode missing chunks in bounded windows, atomically with respect to refresh."""
    with db.transaction():
        if not db.execute("SELECT id FROM forge.projects WHERE id=%s FOR UPDATE", (project_id,)).fetchone():
            raise SafeAPIError(404, "project_missing", "Project not found.")
        last_id = count = 0
        while True:
            rows = db.execute(
                """SELECT c.id, c.content FROM forge.rag_chunks c
                   LEFT JOIN forge.rag_vectors v ON v.chunk_id=c.id
                   WHERE c.project_id=%s AND c.version=%s AND c.id>%s
                     AND v.encoder IS DISTINCT FROM %s AND (%s::text[] IS NULL OR c.path=ANY(%s))
                   ORDER BY c.id LIMIT 32""",
                (project_id, VERSION, last_id, ENCODER, paths, paths),
            ).fetchall()
            if not rows:
                return count
            vectors = encoder.encode([row["content"] for row in rows])
            with db.cursor() as cursor:
                cursor.executemany(
                    """INSERT INTO forge.rag_vectors (chunk_id, encoder, embedding)
                       VALUES (%s, %s, %s::vector)
                       ON CONFLICT (chunk_id) DO UPDATE
                       SET encoder=excluded.encoder, embedding=excluded.embedding""",
                    [(r["id"], ENCODER, Vector(v).to_text()) for r, v in zip(rows, vectors, strict=True)],
                )
            last_id = rows[-1]["id"]
            count += len(rows)
            if progress:
                progress(count)


def search(db, project_id: UUID, encoder: LocalEncoder, question: str, k: int = 5, paths=None):
    """Return the top k source passages. Scores are cosine similarities."""
    if type(k) is not int or not 1 <= k <= 100:
        raise ValueError("k must be an integer between 1 and 100")
    if not isinstance(question, str) or not question.strip():
        raise ValueError("A question is required")
    query = encoder.encode([question.strip()], query=True)[0]
    return db.execute(
        """SELECT c.id, c.project_id, c.path, c.symbol, c.start_line, c.end_line, c.content,
                  1 - (v.embedding <=> %s::vector) AS score
           FROM forge.rag_chunks c JOIN forge.rag_vectors v ON v.chunk_id=c.id
           WHERE c.project_id=%s AND c.version=%s AND v.encoder=%s AND (%s::text[] IS NULL OR c.path=ANY(%s))
           ORDER BY score DESC, c.id LIMIT %s""",
        (Vector(query).to_text(), project_id, VERSION, ENCODER, paths, paths, k),
    ).fetchall()
