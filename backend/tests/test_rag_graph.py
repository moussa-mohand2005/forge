import os
from pathlib import Path
from uuid import uuid4

import pytest

from app.rag_graph import GraphBuilder
from app.rag_graph_search import search, traverse
from app.rag_index import refresh


def make_graph(files):
    builder = GraphBuilder()
    for name, source in files.items():
        builder.add_source(name, source)
    return builder.finish()


def relations(graph):
    return {
        (u[1] or u[0], k, v[1] or v[0], d["resolved"]) for u, v, k, d in graph.edges(keys=True, data=True)
    }


def test_python_imports_inheritance_and_affected_tests():
    graph = make_graph(
        {
            "pkg/base.py": "class Base: pass\ndef clean(): pass",
            "pkg/service.py": "from .base import Base as B, clean as tidy\nclass Service(B):\n def run(self): tidy()",
            "tests/test_api.py": "import pkg.base as api\ndef test_clean(): api.clean()",
            "other.py": "def clean(): pass",
        }
    )
    assert {
        ("pkg/service.py", "IMPORTS", "pkg/base.py", True),
        ("Service", "INHERITS", "Base", True),
        ("Service", "DEFINES", "Service.run", True),
        ("Service.run", "CALLS", "clean", True),
        ("test_clean", "TESTS", "clean", True),
    } <= relations(graph)
    hits = traverse(graph, "who calls clean?", opened="pkg/base.py", depth=1)
    assert "other.py" not in {n[0] for n in hits}
    assert {n[1] for n in hits} >= {"clean", "Service.run", "test_clean"}


def test_typescript_jsx_and_unknown_imports():
    graph = make_graph(
        {
            "Widget.tsx": "export default function Widget(){return <div/>}",
            "Widget.test.tsx": "import View from './Widget'; it('renders it',()=>render(<View/>));",
            "lib.ts": "export class Base {}",
            "view.ts": "import {Base as B} from './lib'; class View extends B {}",
            "remote.js": "import {Widget} from 'external'; function show(){ Widget() }",
        }
    )
    assert {
        ("renders it", "TESTS", "Widget", True),
        ("View", "INHERITS", "Base", True),
        ("show", "CALLS", "Widget", False),
        ("remote.js", "IMPORTS", "external", False),
    } <= relations(graph)
    hits = traverse(graph, opened="Widget.tsx")
    assert not any(n[0] == "remote.js" for n in hits)


def test_member_calls_do_not_fall_back_to_free_functions():
    graph = make_graph(
        {
            "service.py": "def save(): pass\nclass C:\n def go(self): self.save(); self.run()\n def run(self): pass",
            "view.js": "function save() {} class D { go(){ this.save(); this.run() } run(){} }",
        }
    )
    for name in ("C", "D"):
        assert (name + ".go", "CALLS", name + ".run", True) in relations(graph)
        assert (name + ".go", "CALLS", "save", True) not in relations(graph)


def test_cycles_depth_and_unknowns():
    graph = make_graph({"loop.js": "function one(){two(); mystery()} function two(){one(); mystery()}"})
    assert len(traverse(graph, "one", depth=0)) == 1
    assert len(traverse(graph, "one", depth=5, max_nodes=2)) == 2
    assert len(traverse(graph, "one", depth=5)) == 4
    assert not traverse(graph, "unrelated")
    with pytest.raises(ValueError):
        traverse(graph, "one", depth=6)


@pytest.mark.skipif(os.getenv("FORGE_TEST_INDEX") != "1", reason="requires local Forge PostgreSQL")
def test_refresh_replaces_edges_and_returns_current_chunks(tmp_path):
    from dotenv import load_dotenv
    from app.database import database

    load_dotenv(Path(__file__).parents[1] / ".env")
    project = uuid4()
    (tmp_path / "lib.py").write_text("def old(): pass\ndef new(): pass")
    caller = tmp_path / "caller.py"
    with database() as db, db.transaction(force_rollback=True):
        db.execute(
            "INSERT INTO forge.projects(id,path,name) VALUES (%s,%s,'fixture')", (project, str(tmp_path))
        )
        for symbol in ("old", "new"):
            caller.write_text(f"from lib import {symbol}\ndef main(): {symbol}()")
            builder = GraphBuilder()
            refresh(db, project, on_source=builder.add_source)
            result = search(db, project, builder.finish(), "main", depth=1)
            assert {r["symbol"] for r in result["results"] if r["symbol"]} == {"main", symbol}
            assert all(r["project_id"] == project for r in result["results"])
            assert result["results"][0]["symbol"] == "main"
