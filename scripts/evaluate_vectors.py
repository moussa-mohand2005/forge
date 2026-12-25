"""Measure exact target rank on the indexed sample-frontend-app."""
import argparse
import json
import sys
from pathlib import Path
from uuid import UUID

from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
from app.database import database  # noqa: E402
from app.rag_embeddings import LocalEncoder  # noqa: E402
from app.rag_vector import search  # noqa: E402

CASES = [
    ("src/utils/tasks.ts", "getTaskStats",
     "Where is the number of unfinished tasks calculated?",
     "Où calcule-t-on le nombre de tâches inachevées ?",
     "فين كيتحسب عدد المهام اللي مازال ما سالاوش؟"),
    ("src/utils/tasks.ts", "filterTasks",
     "Where do we select only completed tasks?",
     "Où sélectionne-t-on uniquement les tâches terminées ?",
     "فين كنختارو غير المهام اللي سالاو؟"),
    ("src/App.tsx", "App.addTask",
     "Where is a unique identifier generated for a new task?",
     "Où génère-t-on un identifiant unique pour une nouvelle tâche ?",
     "فين كيتصاوب معرّف خاص بكل مهمة جديدة؟"),
    ("src/App.tsx", "App.toggleTask",
     "Where do we switch a task between done and unfinished?",
     "Où bascule-t-on une tâche entre terminée et non terminée ?",
     "فين كنبدلو حالة المهمة من سالات لمازال والعكس؟"),
    ("src/App.tsx", "App.deleteTask",
     "Where is an item removed from the list by its identifier?",
     "Où retire-t-on un élément de la liste par son identifiant ?",
     "فين كنحيدو عنصر من اللائحة بالمعرّف ديالو؟"),
]


def evaluate(db, project_id, encoder):
    report = {}
    for i, language in enumerate(("en", "fr", "ary")):
        ranks = {}
        for path, symbol, *questions in CASES:
            hits = search(db, project_id, encoder, questions[i], 100)
            ranks[symbol] = next((n for n, hit in enumerate(hits, 1)
                                  if (hit["path"], hit["symbol"]) == (path, symbol)), None)
        report[language] = {
            "ranks": ranks,
            "hits_at_5": sum(r is not None and r <= 5 for r in ranks.values()),
        }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id", type=UUID)
    args = parser.parse_args()
    load_dotenv(BACKEND / ".env")
    with database() as db:
        print(json.dumps(evaluate(db, args.project_id, LocalEncoder()), indent=2))
