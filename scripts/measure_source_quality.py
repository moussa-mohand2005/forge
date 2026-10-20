"""Save a reproducible, read-only source snapshot report (never imports targets)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.quality import QualityScanRequest, scan_quality  # noqa: E402 -- project bootstrap


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", help="Workspace under FORGE_WORKSPACE_ROOT")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists; choose a new filename to preserve previous measurements")
    report = scan_quality(QualityScanRequest(workspace_path=args.workspace))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report.model_dump(), stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "output": str(args.output.resolve()), "files": report.files_scanned,
        "scan_limited": report.scan_limited, "skipped": len(report.skipped_files),
        "debt_proxy": report.metrics["technical_debt_proxy"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
