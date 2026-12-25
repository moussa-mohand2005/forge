"""Compare retrieval rankings on fixed source trees without changing saved projects."""

from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter
from uuid import uuid4

import httpx
import psutil
from dotenv import load_dotenv

from rag_generation import CASES, MODES, OUT, PANEL, REV, ROOT, SERVER, pinned
from app import rag_bm25, rag_vector, rag_graph_search
from app.context_selection import ContextSelectionRequest, select_context
from app.database import database
from app.rag_chunks import chunks
from app.rag_graph import GraphBuilder
from app.rag_hybrid import fuse, lexical_query, MIN_COSINE, POOL
from app.rag_index import refresh
from app.rag_embeddings import LocalEncoder

FORGE = """agent_workflow agent_service model_adapters token_budget rag_terms rag_bm25 rag_vector
rag_hybrid rag_index rag_chunks rag_graph_search rag_embeddings rag_api rag_service context_selection
workspace_files docker_sandbox database rag_graph context_imports""".split()
SAMPLE = """README.md TESTING_NOTES.md index.html src/App.css src/App.tsx src/components/TaskFilters.tsx
src/components/TaskForm.test.tsx src/components/TaskForm.tsx src/components/TaskList.tsx
src/data/initialTasks.ts src/examples/buggyTaskLogic.ts src/main.tsx src/types.ts
src/utils/tasks.test.ts src/utils/tasks.ts vite.config.ts""".split()
BUDGET = 320


def save(name, data):
    (OUT / name).write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def measure(fn):
    start = perf_counter()
    result = fn()
    return result, round((perf_counter() - start) * 1000, 3)


def snapshot(folder, name):
    paths = SAMPLE if name == "sample" else [f"backend/app/{n}.py" for n in FORGE]
    for path in paths:
        file = folder / path
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_bytes(
            pinned(("sample-frontend-app/" if name == "sample" else "") + path).encode()
        )


def index(db, project, folder, encoder):
    files = {}

    def build():
        refresh(db, project, on_source=lambda p, s: files.update({p: s}))
        return rag_vector.embed_project(db, project, encoder)

    count, build_ms = measure(build)
    size = db.execute(
        """SELECT sum(pg_column_size(c)+pg_column_size(v)) +
        (SELECT sum(pg_column_size(f)) FROM forge.rag_files f WHERE project_id=%s) AS bytes
        FROM forge.rag_chunks c JOIN forge.rag_vectors v ON v.chunk_id=c.id WHERE c.project_id=%s""",
        (project, project),
    ).fetchone()["bytes"]
    # Savepoint keeps original IDs and ranks after the edit benchmark.
    change = sorted(files)[0]
    target = folder / change
    original = target.read_bytes()
    with db.transaction(force_rollback=True):
        target.write_bytes(original + b"\n# Local benchmark marker\n")

        def update():
            refresh(db, project)
            return rag_vector.embed_project(db, project, encoder)

        changed, update_ms = measure(update)
        target.write_bytes(original)
    return files, dict(
        files=len(files),
        chunks=count,
        row_bytes=int(size),
        build_ms=build_ms,
        changed_path=change,
        updated_chunks=changed,
        update_ms=update_ms,
    )


def selector(q, files, collected):
    items = select_context(
        ContextSelectionRequest(
            selected_file=q["opened"],
            selected_content=files[q["opened"]],
            candidates=collected["candidates"],
        )
    ).items
    # Use the exact candidate order, then normalize passage granularity for scoring.
    from itertools import zip_longest

    ordered = []
    for item in items:
        output = []
        for part in chunks(item.content, Path(item.path).suffix):
            output.append(
                dict(
                    path=item.path,
                    content=part.content,
                    start_line=item.start_line + part.start_line - 1,
                    end_line=item.start_line + part.end_line - 1,
                )
            )
        ordered.append(output)
    return [s for group in zip_longest(*ordered) for s in group if s]


def rankings(db, project, q, files, encoder, collected, hybrid_only=False):
    question = q["question"]
    words = lexical_query(question)

    def graph():
        builder = GraphBuilder()
        for p, s in files.items():
            builder.add_source(p, s)
        return rag_graph_search.search(
            db, project, builder.finish(), words, q["opened"], k=POOL
        )["results"]

    rows, ms = {"none": []}, {"none": 0}
    if not hybrid_only:
        rows["selector"], ms["selector"] = measure(
            lambda: selector(q, files, collected)
        )
        ms["selector"] += collected["ms"]
    rows["bm25"], ms["bm25"] = measure(
        lambda: rag_bm25.search(db, project, words, POOL) if words else []
    )
    rows["vector"], ms["vector"] = measure(
        lambda: [
            h
            for h in rag_vector.search(db, project, encoder, question, POOL)
            if h["score"] >= MIN_COSINE
        ]
    )
    rows["graph"], ms["graph"] = measure(graph)
    for mode, engines in (
        ("pair", ["vector", "bm25"]),
        ("triple", ["vector", "bm25", "graph"]),
    ):
        if hybrid_only and mode == "pair":
            continue
        rows[mode], duration = measure(
            lambda: fuse(
                project,
                {e: rows[e] for e in engines},
                {p: s.encode() for p, s in files.items()},
            )
        )
        ms[mode] = duration + sum(ms[e] for e in engines)
    return rows, ms


def pack(results, tokens):
    excerpts = []
    for i, row in enumerate(results[:3], 1):
        text = f"[{i}] {row['path']} L{row['start_line']}-{row['end_line']}\n{row['content']}\n"
        if tokens("".join(excerpts) + text) > BUDGET:
            break
        excerpts.append(text)
    joined = "".join(excerpts)
    return joined, len(excerpts), tokens(joined)


def main():
    load_dotenv(ROOT / "backend/.env")
    questions = json.loads((OUT / "questions.json").read_text(encoding="utf-8"))
    extra = [
        dict(
            id=f"T{i + 1}",
            project="forge",
            opened="backend/app/rag_bm25.py",
            question=f"tokenize {value}",
            gold=[],
        )
        for i, value in enumerate(CASES)
    ]
    prompts, raw, meta = (
        defaultdict(dict),
        [],
        dict(revision=REV, context_budget=BUDGET),
    )
    proc = psutil.Process()
    rss = [proc.memory_info().rss]
    stop = Event()

    def sample():
        while not stop.wait(0.05):
            rss.append(proc.memory_info().rss)

    Thread(target=sample, daemon=True).start()
    encoder, meta["load_ms"] = measure(LocalEncoder)
    with (
        httpx.Client(base_url=SERVER, timeout=600, trust_env=False) as client,
        database() as db,
    ):
        cache = {"": 0}

        def tokens(s):
            if s not in cache:
                r = client.post(
                    "/tokenize",
                    json={"content": s, "add_special": False, "parse_special": False},
                )
                r.raise_for_status()
                cache[s] = len(r.json()["tokens"])
            return cache[s]

        for name in ["sample", "forge"]:
            tasks = [q for q in questions + extra if q["project"] == name]
            with TemporaryDirectory() as tmp, db.transaction(force_rollback=True):
                folder, project = Path(tmp), uuid4()
                snapshot(folder, name)
                db.execute(
                    "INSERT INTO forge.projects(id,path,name) VALUES (%s,%s,'study')",
                    (project, tmp),
                )
                files, meta[name] = index(db, project, folder, encoder)
                meta[name]["corpus"] = {
                    p: sha256(s.encode()).hexdigest() for p, s in sorted(files.items())
                }
                print(name, len(files), meta[name]["chunks"], flush=True)
                selector_files = dict(files)
                if name == "forge":
                    selector_files["backend/app/__init__.py"] = ""
                data = json.dumps(
                    dict(files=selector_files, opened=[q["opened"] for q in tasks])
                )
                collected = json.loads(
                    subprocess.check_output(
                        ["node", str(ROOT / "scripts/rag_selector.cjs")],
                        input=data.encode(),
                        cwd=ROOT,
                    )
                )
                for q, current in zip(tasks, collected, strict=True):
                    for gold in q["gold"]:
                        assert (
                            1
                            <= gold["start"]
                            <= gold["end"]
                            <= len(files[gold["path"]].splitlines())
                        ), q
                    rows, times = rankings(db, project, q, files, encoder, current)
                    for mode in MODES:
                        results = rows[mode][:10]
                        text, used, n = pack(results, tokens)
                        if q["id"] in PANEL or q in extra:
                            prompts[q["id"]][mode] = text
                        if q in extra:
                            continue
                        raw.append(
                            dict(
                                id=q["id"],
                                mode=mode,
                                ms=round(times[mode], 3),
                                tokens=n,
                                used=used,
                                hits=[
                                    [s["path"], s["start_line"], s["end_line"]]
                                    for s in results
                                ],
                            )
                        )
    stop.set()
    meta.update(
        initial_rss=rss[0],
        peak_rss=max(rss),
        questions_sha256=sha256(
            (OUT / "questions.json").read_text(encoding="utf-8").encode()
        ).hexdigest(),
    )
    save("index.json", meta)
    save("prompts.json", prompts)
    (OUT / "rankings.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in raw), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
