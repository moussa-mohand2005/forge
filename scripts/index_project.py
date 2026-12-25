"""Refresh the local retrieval index for one saved workspace."""

import argparse
import json
from pathlib import Path
import sys
from uuid import UUID

from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
from app.database import database  # noqa: E402
from app.rag_index import refresh  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id", type=UUID)
    parser.add_argument("--vectors", action="store_true", help="Embed new chunks locally")
    queries = parser.add_mutually_exclusive_group()
    queries.add_argument("--query", help="Refresh vectors and search the saved project")
    queries.add_argument("--bm25", help="Search source text, filenames and symbols without a model")
    parser.add_argument("-k", type=int, default=5)
    args = parser.parse_args()
    load_dotenv(BACKEND / ".env")
    with database() as db:
        stats = refresh(db, args.project_id)
        if args.vectors or args.query is not None:
            from app.rag_vector import LocalEncoder, embed_project, search

            if not db.execute("SELECT to_regclass('forge.rag_vectors') AS table_name").fetchone()["table_name"]:
                parser.error("Enable pgvector with scripts/rag_infrastructure.py enable first")
            encoder = LocalEncoder()
            stats["embedded"] = embed_project(db, args.project_id, encoder)
            if args.query is not None:
                stats["results"] = search(db, args.project_id, encoder, args.query, args.k)
        if args.bm25 is not None:
            from app.rag_bm25 import search as lexical_search

            stats["results"] = lexical_search(db, args.project_id, args.bm25, args.k)
    print(json.dumps(stats, default=str, indent=2))


if __name__ == "__main__":
    main()
