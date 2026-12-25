"""Paired cold Python worker footprints, including first index for hybrid."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from uuid import uuid4

import psutil
from dotenv import load_dotenv

import evaluate_rag as study


def probe(mode):
    load_dotenv(study.ROOT / "backend/.env")
    tasks = json.loads((study.OUT / "questions.json").read_text(encoding="utf-8"))
    q = next(q for q in tasks if q["id"] == "F11")
    with (
        TemporaryDirectory() as tmp,
        study.database() as db,
        db.transaction(force_rollback=True),
    ):
        folder, project = Path(tmp), uuid4()
        study.snapshot(folder, "forge")
        db.execute(
            "INSERT INTO forge.projects(id,path,name) VALUES (%s,%s,'study')",
            (project, tmp),
        )
        files = {
            p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8")
            for p in folder.rglob("*.py")
        }
        data = dict(
            files={**files, "backend/app/__init__.py": ""}, opened=[q["opened"]]
        )
        (collected,) = json.loads(
            subprocess.check_output(
                ["node", str(study.ROOT / "scripts/rag_selector.cjs")],
                input=json.dumps(data).encode(),
            )
        )
        proc = psutil.Process()
        rss = [proc.memory_info().rss]
        stop = Event()

        def poll():
            while not stop.wait(0.01):
                rss.append(proc.memory_info().rss)

        Thread(target=poll, daemon=True).start()
        if mode == "selector":
            rows = study.selector(q, files, collected)
        else:
            encoder = study.LocalEncoder()
            study.refresh(db, project)
            study.rag_vector.embed_project(db, project, encoder)
            rows = study.rankings(
                db, project, q, files, encoder, collected, hybrid_only=True
            )[0]["triple"]
        stop.set()
        rss.append(proc.memory_info().rss)
        return dict(id=q["id"], hits=len(rows), initial_rss=rss[0], peak_rss=max(rss))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        study.save(
            "memory.json",
            {
                mode: json.loads(
                    subprocess.check_output([sys.executable, __file__, mode])
                )
                for mode in ("selector", "triple")
            },
        )
    else:
        print(json.dumps(probe(sys.argv[1])))
