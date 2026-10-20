"""Print the read-only platform release gate before fine-tuning."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.release_readiness import build_release_readiness  # noqa: E402


result = build_release_readiness(ROOT)
print(json.dumps(result, indent=2, ensure_ascii=False))
raise SystemExit(0 if result["status"] == "ready_for_finetuning" else 1)
