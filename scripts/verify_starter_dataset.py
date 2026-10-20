"""Cross-platform validation for the small starter training dataset."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def verify_dataset(directory: Path, expected_rows: int = 8) -> int:
    roles = ["system", "user", "assistant"]
    total = 0
    for name in ("train.jsonl", "validation.jsonl"):
        path = directory / name
        if not path.is_file():
            raise ValueError(f"Dataset split was not found: {path}")
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{name} line {line_number} is not valid JSON") from error
            messages = row.get("messages")
            if not isinstance(messages, list) or [item.get("role") for item in messages] != roles:
                raise ValueError(f"{name} line {line_number} has an invalid message role sequence")
            if any(not isinstance(item.get("content"), str) or not item["content"].strip() for item in messages):
                raise ValueError(f"{name} line {line_number} contains an empty message")
            total += 1
    if total != expected_rows:
        raise ValueError(f"Expected {expected_rows} dataset rows, found {total}")
    return total


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, default=Path("training"))
    args = parser.parse_args()
    total = verify_dataset(args.directory)
    print(f"Training dataset is valid: {total} rows across train and validation.")


if __name__ == "__main__":
    main()
