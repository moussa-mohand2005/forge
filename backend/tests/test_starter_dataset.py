import json
from pathlib import Path

import pytest

from scripts.verify_starter_dataset import verify_dataset


def _write_split(directory: Path, name: str, rows: list[dict]) -> None:
    (directory / name).write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")


def _row() -> dict:
    return {"messages": [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "user"},
        {"role": "assistant", "content": "assistant"},
    ]}


def test_verify_starter_dataset_accepts_valid_splits(tmp_path: Path):
    _write_split(tmp_path, "train.jsonl", [_row(), _row()])
    _write_split(tmp_path, "validation.jsonl", [_row(), _row()])
    assert verify_dataset(tmp_path, expected_rows=4) == 4


def test_verify_starter_dataset_rejects_wrong_roles(tmp_path: Path):
    row = _row()
    row["messages"][1]["role"] = "assistant"
    _write_split(tmp_path, "train.jsonl", [row])
    _write_split(tmp_path, "validation.jsonl", [])
    with pytest.raises(ValueError, match="message role sequence"):
        verify_dataset(tmp_path, expected_rows=1)
