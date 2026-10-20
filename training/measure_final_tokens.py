"""Measure Qwen token lengths for every record in the final archives."""

from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path

from tokenizers import Tokenizer


def iter_rows(archive_path: Path):
    with zipfile.ZipFile(archive_path) as archive:
        for name in sorted(n for n in archive.namelist() if n.endswith(".jsonl")):
            with archive.open(name) as stream:
                for line in stream:
                    if line.strip():
                        yield json.loads(line)


def render(row: dict) -> str:
    messages = row.get("messages") if isinstance(row.get("messages"), list) else []
    parts = []
    for message in messages:
        if isinstance(message, dict):
            parts.append(f"<|im_start|>{message.get('role', '')}\n{message.get('content', '')}<|im_end|>\n")
    return "".join(parts)


def measure(path: Path, tokenizer: Tokenizer, batch_size: int = 256) -> dict:
    count = 0
    missing = 0
    minimum = None
    maximum = 0
    total = 0
    over_2048 = 0
    batch = []
    for row in iter_rows(path):
        batch.append(render(row))
        if len(batch) < batch_size:
            continue
        lengths = [len(encoded.ids) for encoded in tokenizer.encode_batch(batch, add_special_tokens=False)]
        count += len(lengths)
        total += sum(lengths)
        maximum = max(maximum, max(lengths, default=0))
        minimum = min(minimum if minimum is not None else lengths[0], min(lengths, default=minimum or 0))
        over_2048 += sum(length > 2048 for length in lengths)
        batch.clear()
    if batch:
        lengths = [len(encoded.ids) for encoded in tokenizer.encode_batch(batch, add_special_tokens=False)]
        count += len(lengths)
        total += sum(lengths)
        maximum = max(maximum, max(lengths, default=0))
        minimum = min(minimum if minimum is not None else lengths[0], min(lengths, default=minimum or 0))
        over_2048 += sum(length > 2048 for length in lengths)
    return {
        "measured_records": count,
        "minimum": minimum,
        "maximum": maximum,
        "average": round(total / count, 2) if count else None,
        "over_2048": over_2048,
        "tokenizer": "Qwen2.5-Coder-7B-Instruct tokenizer.json; chat-role serialization",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("datasets/final-clean-2"))
    parser.add_argument("--tokenizer", type=Path, default=Path("training/tokenizers/Qwen2.5-Coder-7B-Instruct/tokenizer.json"))
    args = parser.parse_args()
    tokenizer = Tokenizer.from_file(str(args.tokenizer))
    manifest_path = args.root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for name, entry in manifest["datasets"].items():
        entry["token_count"] = measure(args.root / f"{name}-final.zip", tokenizer)
    manifest["token_measurement"] = "completed"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({name: entry["token_count"] for name, entry in manifest["datasets"].items()}, indent=2))


if __name__ == "__main__":
    main()
