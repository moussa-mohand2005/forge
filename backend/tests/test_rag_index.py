import os
from pathlib import Path
from uuid import uuid4

import pytest

from app import rag_index
from app.rag_chunks import chunks, MAX_CHUNK_BYTES
from app.rag_sources import sources
from app.workspace_files import MAX_BYTES


@pytest.mark.parametrize(
    "suffix,code,symbols",
    [
        (
            ".py",
            "@wrapper\nclass Store:\n    def save(self): pass\n\ndef read(): pass",
            ["Store", "Store.save", "read"],
        ),
        (
            ".ts",
            "export class A { run(): void {} }\nexport const add = (n:number) => n+1",
            ["A", "A.run", "add"],
        ),
        (".tsx", "export function View(){return <div/>}\nconst App = () => <View/>", ["View", "App"]),
        (".js", "class B { go() {} }\nfunction hello() {}", ["B", "B.go", "hello"]),
    ],
)
def test_symbols(suffix, code, symbols):
    parts = list(chunks(code, suffix))
    assert list(dict.fromkeys(p.symbol for p in parts)) == symbols
    assert parts[0].start_line == 1
    assert parts[-1].end_line == code.count("\n") + 1
    assert all(p.start_line <= p.end_line for p in parts)


def test_markdown():
    parts = list(chunks("# Intro\n~~~sh\n# inside\n~~~\n## Usage\nbody\n\nExamples\n---\n", ".md"))
    assert [(p.symbol, p.start_line, p.end_line) for p in parts] == [
        ("Intro", 1, 4),
        ("Usage", 5, 7),
        ("Examples", 8, 9),
    ]


def test_long_unicode_line():
    text = "文" * 1200 + "\nmore"
    parts = list(chunks(text, ".txt"))
    assert "".join(p.content for p in parts) == text
    assert all(len(p.content.encode()) <= MAX_CHUNK_BYTES for p in parts)
    assert parts[-1].end_line == 2


def test_sources_without_git(tmp_path, monkeypatch):
    for path in [
        "src/app.ts",
        "tests/test_app.py",
        "README.md",
        "src/private.py",
        "node_modules/a.js",
        "coverage/a.js",
        "dist/a.ts",
        ".env.dev.py",
        "credentials.txt",
        "hidden.js",
        "denied.py",
        "vendor/b.py",
        "lib.min.js",
    ]:
        file = tmp_path / path
        file.parent.mkdir(exist_ok=True)
        file.write_text("ok")
    (tmp_path / ".gitignore").write_text("hidden.js\n")
    (tmp_path / "src/.gitignore").write_text("/private.py\n")
    for i, value in enumerate(
        [
            b"\0binary",
            b"\xff",
            b"b" * (MAX_BYTES + 1),
            b"DB_PASSWORD='example'",
            b"-----BEGIN PRIVATE KEY-----",
            b"Bearer example",
            b"token = 'example'",
        ]
    ):
        (tmp_path / f"file{i}.py").write_bytes(value)
    original = Path.open

    def guarded(path, *args, **kwargs):
        if path.name == "denied.py":
            raise PermissionError
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded)
    assert set(dict(sources(tmp_path))) == {"src/app.ts", "tests/test_app.py", "README.md"}


def test_link(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    target = tmp_path / "outside.md"
    target.write_text("outside")
    try:
        (root / "linked.md").symlink_to(target)
    except OSError:
        pytest.skip("Symlink privilege unavailable")
    assert not list(sources(root))


@pytest.mark.skipif(os.getenv("FORGE_TEST_INDEX") != "1", reason="requires local Forge PostgreSQL")
def test_incremental_postgres(tmp_path, monkeypatch):
    from dotenv import load_dotenv
    from app.database import database

    load_dotenv(Path(__file__).parents[1] / ".env")
    project, other = uuid4(), uuid4()
    file = tmp_path / "src.py"
    file.write_text("def one(): return 1\ndef two(): return 2")
    second = tmp_path / "second"
    second.mkdir()
    (second / "src.py").write_text(file.read_text())
    (tmp_path / ".gitignore").write_text("second/\n")
    with database() as db, db.transaction(force_rollback=True):
        for key, folder in [(project, tmp_path), (other, second)]:
            db.execute(
                "INSERT INTO forge.projects(id,path,name) VALUES (%s,%s,'fixture')", (key, str(folder))
            )
            assert rag_index.refresh(db, key)["inserted_chunks"] == 2

        def rows(key=project):
            return db.execute(
                "SELECT * FROM forge.rag_chunks WHERE project_id=%s ORDER BY start_line", (key,)
            ).fetchall()

        original = rows()
        assert rag_index.refresh(db, project)["unchanged_files"] == 1
        file.write_text("def one():\n    return 3\ndef two(): return 2")
        stats = rag_index.refresh(db, project)
        assert stats["inserted_chunks"] == stats["removed_chunks"] == stats["updated_locations"] == 1
        assert rows()[1]["id"] == original[1]["id"]
        assert rows()[1]["start_line"] == 3
        file = file.rename(tmp_path / "new.py")
        rag_index.refresh(db, project)
        assert {r["path"] for r in rows()} == {"new.py"}
        monkeypatch.setattr(rag_index, "VERSION", 2)
        rag_index.refresh(db, project)
        assert {r["version"] for r in rows()} == {2}
        file.write_text("API_KEY = 'example'")
        rag_index.refresh(db, project)
        assert not rows()
        file.write_text("def restored(): pass")
        rag_index.refresh(db, project)
        file.unlink()
        assert rag_index.refresh(db, project)["removed_files"] == 1
        assert not rows()
        assert len(rows(other)) == 2
