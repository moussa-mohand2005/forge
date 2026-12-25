"""Transactional refresh of a single registered Forge project."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from app.errors import SafeAPIError
from app.rag_chunks import chunks
from app.rag_sources import sources
from app.workspace_files import root_path

VERSION = 1


def sync_chunks(db, project_id, path, text, stats):
    rows = db.execute(
        """SELECT id, version, digest, occurrence, symbol, start_line, end_line
           FROM forge.rag_chunks WHERE project_id=%s AND path=%s""",
        (project_id, path),
    )
    old = {(r["version"], r["digest"], r["occurrence"]): r for r in rows}
    counts = Counter()
    inserts, updates = [], []
    for part in chunks(text, Path(path).suffix.lower()):
        digest = part.digest
        counts[digest] += 1
        key = (VERSION, digest, counts[digest])
        metadata = (part.symbol, part.start_line, part.end_line)
        row = old.pop(key, None)
        if row is None:
            inserts.append((project_id, path, *key, *metadata, part.content))
        elif metadata != (row["symbol"], row["start_line"], row["end_line"]):
            updates.append((*metadata, row["id"]))
    with db.cursor() as cursor:
        if old:
            cursor.execute(
                "DELETE FROM forge.rag_chunks WHERE id = ANY(%s)", ([r["id"] for r in old.values()],)
            )
        if updates:
            cursor.executemany(
                "UPDATE forge.rag_chunks SET symbol=%s, start_line=%s, end_line=%s WHERE id=%s", updates
            )
        if inserts:
            cursor.executemany(
                """INSERT INTO forge.rag_chunks
                   (project_id,path,version,digest,occurrence,symbol,start_line,end_line,content)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                inserts,
            )
    stats["inserted_chunks"] += len(inserts)
    stats["updated_locations"] += len(updates)
    stats["removed_chunks"] += len(old)


def refresh(db, project_id: UUID, *, on_source=None, paths=None):
    stats = dict(
        changed_files=0,
        unchanged_files=0,
        removed_files=0,
        inserted_chunks=0,
        updated_locations=0,
        removed_chunks=0,
    )
    with db.transaction():
        project = db.execute(
            "SELECT path FROM forge.projects WHERE id=%s FOR UPDATE", (project_id,)
        ).fetchone()
        if not project:
            raise SafeAPIError(404, "project_missing", "Project not found.")
        root = root_path(project["path"])
        files = db.execute(
            "SELECT path,digest,version FROM forge.rag_files WHERE project_id=%s", (project_id,)
        )
        old = {r["path"]: (r["digest"], r["version"]) for r in files if paths is None or r["path"] in paths}
        for path, text in sources(root, paths):
            if on_source is not None:
                on_source(path, text)
            digest = sha256(text.encode()).hexdigest()
            if old.pop(path, None) == (digest, VERSION):
                stats["unchanged_files"] += 1
                continue
            db.execute(
                """INSERT INTO forge.rag_files(project_id,path,digest,version) VALUES (%s,%s,%s,%s)
                   ON CONFLICT (project_id,path) DO UPDATE SET digest=excluded.digest,version=excluded.version""",
                (project_id, path, digest, VERSION),
            )
            sync_chunks(db, project_id, path, text, stats)
            stats["changed_files"] += 1
        if old:
            stats["removed_files"] = len(old)
            params = (project_id, list(old))
            stats["removed_chunks"] += db.execute(
                "DELETE FROM forge.rag_chunks WHERE project_id=%s AND path=ANY(%s)", params
            ).rowcount
            db.execute("DELETE FROM forge.rag_files WHERE project_id=%s AND path=ANY(%s)", params)
        db.execute("""INSERT INTO forge.rag_status(project_id) VALUES (%s)
                    ON CONFLICT (project_id) DO UPDATE SET updated_at=clock_timestamp()""", (project_id,))
    return stats
