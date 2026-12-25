"""Local workspace index commands. Mounted under workspace authentication."""

from hashlib import sha256
from threading import Lock
from time import perf_counter
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks
from pydantic import BaseModel, Field

from app.database import database
from app.errors import SafeAPIError
from app.rag_embeddings import MODEL_ID
from app.rag_service import Scope, lookup, record_retrieval
from app.workspace_files import root_path

router = APIRouter(prefix="/projects/{project_id}/knowledge")
_jobs = {}
_lock = Lock()


class Query(Scope):
    question: str = Field(min_length=1, max_length=12000, pattern=r"\S")


class Citation(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    digest: str = Field(pattern="^[a-f0-9]{64}$")
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)


def project(db, project_id, lock=False):
    sql = "SELECT path FROM forge.projects WHERE id=%s"
    row = db.execute(sql + (" FOR UPDATE" if lock else ""), (project_id,)).fetchone()
    if not row:
        raise SafeAPIError(404, "project_missing", "Project not found.")
    return row["path"]


@router.get("")
def status(project_id: UUID):
    with database() as db:
        project(db, project_id)
        row = db.execute(
            """SELECT
          (SELECT count(*) FROM forge.rag_files WHERE project_id=%s) AS files,
          (SELECT count(*) FROM forge.rag_chunks WHERE project_id=%s) AS chunks,
          (SELECT updated_at FROM forge.rag_status WHERE project_id=%s) AS updated_at""",
            (project_id, project_id, project_id),
        ).fetchone()
        vectors = 0
        if db.execute("SELECT to_regclass('forge.rag_vectors') AS rel").fetchone()["rel"]:
            from app.rag_vector import ENCODER

            vectors = db.execute(
                """SELECT count(*) AS n FROM forge.rag_vectors v
                JOIN forge.rag_chunks c ON c.id=v.chunk_id WHERE c.project_id=%s AND v.encoder=%s""",
                (project_id, ENCODER),
            ).fetchone()["n"]
    return dict(
        **row, vectors=vectors, model=MODEL_ID, **_jobs.get(project_id, {"stage": "idle", "processed": 0})
    )


def run_index(project_id, rebuild):

    def update(stage, count):
        _jobs[project_id] = dict(stage=stage, processed=count)

    try:
        from app.rag_index import refresh
        from app.rag_vector import LocalEncoder, embed_project

        with database() as db:
            project(db, project_id, True)
            if rebuild:
                db.execute("DELETE FROM forge.rag_files WHERE project_id=%s", (project_id,))

            def scanned(path, text):
                update("scanning", _jobs[project_id]["processed"] + 1)

            refresh(db, project_id, on_source=scanned)
            update("embedding", 0)
            embed_project(db, project_id, LocalEncoder(), progress=lambda n: update("embedding", n))
    except Exception:
        update("failed", 0)
    else:
        update("idle", 0)


def ensure_idle(project_id):
    if _jobs.get(project_id, {}).get("stage") in {"scanning", "embedding"}:
        raise SafeAPIError(409, "index_busy", "Indexing is already in progress.")


@router.post("/index", status_code=202)
def start(project_id: UUID, background: BackgroundTasks, rebuild: bool = False):
    with database() as db:
        project(db, project_id)
    with _lock:
        ensure_idle(project_id)
        _jobs[project_id] = {"stage": "scanning", "processed": 0}
    background.add_task(run_index, project_id, rebuild)
    return {"stage": "scanning"}


@router.post("/clear")
def clear(project_id: UUID):
    with _lock, database() as db:
        ensure_idle(project_id)
        project(db, project_id, True)
        db.execute("DELETE FROM forge.rag_files WHERE project_id=%s", (project_id,))
        db.execute("DELETE FROM forge.rag_status WHERE project_id=%s", (project_id,))
        _jobs.pop(project_id, None)
    return {"cleared": True}


@router.post("/search")
def search(project_id: UUID, query: Query):
    started = perf_counter()
    report = lookup(project_id, query, query.question)
    record_retrieval(
        started,
        report["mode"],
        report["results"],
        failed=all(e["status"] == "failed" for e in report["engines"].values()),
    )
    return report


@router.post("/reference")
def reference(project_id: UUID, citation: Citation):
    from app.rag_sources import sources

    with database() as db:
        root = root_path(project(db, project_id))
    for path, text in sources(root, [citation.path]):
        if (
            sha256(text.encode()).hexdigest() == citation.digest
            and citation.start_line <= citation.end_line <= text.count("\n") + 1
        ):
            return {"valid": True}
    return {"valid": False}
