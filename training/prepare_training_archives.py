"""Prepare token-budget-safe JSONL ZIP archives for later fine-tuning.

The command is deliberately independent from model inference. It streams one
record at a time, preserves the declared split, and writes a new archive
atomically without overwriting an existing artifact.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Iterator


SPLITS = ("train", "validation", "test")
TokenCounter = Callable[[list[dict[str, Any]]], int]


def _iter_rows(source: Path) -> Iterator[dict[str, Any]]:
    if source.suffix.lower() == ".zip":
        with zipfile.ZipFile(source) as archive:
            members = sorted(name for name in archive.namelist() if name.endswith(".jsonl"))
            for member in members:
                with archive.open(member) as stream:
                    for raw in stream:
                        if raw.strip():
                            yield json.loads(raw)
        return
    with source.open("r", encoding="utf-8") as stream:
        for raw in stream:
            if raw.strip():
                yield json.loads(raw)


def _default_token_counter(tokenizer_path: Path) -> TokenCounter:
    try:
        from transformers import AutoTokenizer
    except ImportError as error:  # pragma: no cover - depends on optional CLI environment
        raise RuntimeError("transformers is required when a tokenizer is supplied") from error

    tokenizer = AutoTokenizer.from_pretrained(str(tokenizer_path), local_files_only=True)

    def count(messages: list[dict[str, Any]]) -> int:
        rendered = tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=False,
        )
        return len(rendered)

    return count


def _validate_split(row: dict[str, Any]) -> str:
    split = row.get("split")
    if split not in SPLITS:
        raise ValueError(f"Invalid split: {split!r}")
    return split


def _count_row_tokens(row: dict[str, Any], token_counter: TokenCounter | None) -> int:
    value = row.get("token_count")
    # An explicit tokenizer is authoritative: cached counts may use a different
    # chat template and must not bypass the final training budget.
    if token_counter is None and isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    messages = row.get("messages")
    if not isinstance(messages, list) or not all(isinstance(item, dict) for item in messages):
        raise ValueError("messages are required to count tokens")
    if token_counter is None:
        raise ValueError("token_count is missing and no tokenizer was supplied")
    counted = token_counter(messages)
    if not isinstance(counted, int) or counted < 0:
        raise ValueError("tokenizer returned an invalid token count")
    return counted


def prepare_archive(
    source: Path,
    output: Path,
    *,
    max_tokens: int = 2048,
    token_counter: TokenCounter | None = None,
) -> dict[str, Any]:
    """Write a filtered archive and return bounded preparation statistics."""
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    accepted = 0
    processed = 0
    rejected: Counter[str] = Counter()
    temp_fd, temp_name = tempfile.mkstemp(prefix=f".{output.stem}-", suffix=".zip", dir=output.parent)
    os.close(temp_fd)
    temporary = Path(temp_name)
    try:
        handles = {split: tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) for split in SPLITS}
        try:
            for row in _iter_rows(source):
                processed += 1
                try:
                    split = _validate_split(row)
                    token_count = _count_row_tokens(row, token_counter)
                except ValueError as error:
                    reason = "invalid_split" if "split" in str(error).lower() else "invalid_record"
                    rejected[reason] += 1
                    continue
                if token_count > max_tokens:
                    rejected["token_budget_exceeded"] += 1
                    continue
                row = dict(row)
                row["token_count"] = token_count
                row["prepared_for_training"] = True
                handles[split].write(json.dumps(row, ensure_ascii=False) + "\n")
                accepted += 1
        finally:
            for handle in handles.values():
                handle.close()
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for split in SPLITS:
                archive.write(handles[split].name, arcname=f"{split}.jsonl")
        os.replace(temporary, output)
    finally:
        for handle in locals().get("handles", {}).values():
            try:
                os.unlink(handle.name)
            except FileNotFoundError:
                pass
        if temporary.exists():
            temporary.unlink()
    return {
        "source": str(source),
        "output": str(output),
        "max_tokens": max_tokens,
        "processed": processed,
        "accepted": accepted,
        "rejected": dict(rejected),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--max-tokens", type=int, default=2048)
    parser.add_argument("--tokenizer-path", type=Path)
    args = parser.parse_args()
    token_counter = _default_token_counter(args.tokenizer_path) if args.tokenizer_path else None
    report = prepare_archive(args.source, args.output, max_tokens=args.max_tokens, token_counter=token_counter)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
