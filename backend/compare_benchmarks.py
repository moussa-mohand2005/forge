"""Compare two JSON reports produced by backend/benchmark_real.py."""

import argparse
import json
from pathlib import Path

try:
    from app.benchmark_compare import compare_reports
except ModuleNotFoundError:
    from backend.app.benchmark_compare import compare_reports


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare two Forge real-inference benchmark reports")
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    before = json.loads(args.before.read_text(encoding="utf-8-sig"))
    after = json.loads(args.after.read_text(encoding="utf-8-sig"))
    comparison = compare_reports(before, after)
    args.output.write_text(json.dumps(comparison, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(comparison["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
