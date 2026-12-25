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
    args = parser.parse_args()
    load_dotenv(BACKEND / ".env")
    with database() as db:
        stats = refresh(db, args.project_id)
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
