"""Create final archives whose records fit the 2,048-token training budget."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from tokenizers import Tokenizer


SPLITS = ("train", "validation", "test")


def render(row: dict) -> str:
    messages = row.get("messages") if isinstance(row.get("messages"), list) else []
    return "".join(
        f"<|im_start|>{m.get('role', '')}\n{m.get('content', '')}<|im_end|>\n"
        for m in messages if isinstance(m, dict)
    )


def process_one(args: tuple[str, str, str, str]) -> tuple[str, dict]:
    name, source_name, output_dir_name, tokenizer_name = args
    source = Path(source_name)
    output_dir = Path(output_dir_name)
    tokenizer = Tokenizer.from_file(tokenizer_name)
    staging = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=output_dir))
    stats = {split: 0 for split in SPLITS}
    stats["dropped_over_2048"] = 0
    try:
        writers = {split: (staging / f"{split}.jsonl").open("w", encoding="utf-8") for split in SPLITS}
        try:
            with zipfile.ZipFile(source) as archive:
                for member in archive.namelist():
                    if not member.endswith(".jsonl"):
                        continue
                    split = next((s for s in SPLITS if s in Path(member).stem), None)
                    if split is None:
                        continue
                    batch: list[dict] = []
                    with archive.open(member) as stream:
                        for raw in stream:
                            if not raw.strip():
                                continue
                            batch.append(json.loads(raw))
                            if len(batch) < 256:
                                continue
                            lengths = [len(x.ids) for x in tokenizer.encode_batch([render(row) for row in batch], add_special_tokens=False)]
                            for row, length in zip(batch, lengths):
                                if length > 2048:
                                    stats["dropped_over_2048"] += 1
                                    continue
                                row["token_count"] = length
                                row["split"] = split
                                writers[split].write(json.dumps(row, ensure_ascii=False) + "\n")
                                stats[split] += 1
                            batch.clear()
                        if batch:
                            lengths = [len(x.ids) for x in tokenizer.encode_batch([render(row) for row in batch], add_special_tokens=False)]
                            for row, length in zip(batch, lengths):
                                if length > 2048:
                                    stats["dropped_over_2048"] += 1
                                    continue
                                row["token_count"] = length
                                row["split"] = split
                                writers[split].write(json.dumps(row, ensure_ascii=False) + "\n")
                                stats[split] += 1
        finally:
            for writer in writers.values():
                writer.close()
        output = output_dir / f"{name}-final.zip"
        temporary = output_dir / f".{name}-final.tmp.zip"
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for split in SPLITS:
                archive.write(staging / f"{split}.jsonl", arcname=f"{split}.jsonl")
        os.replace(temporary, output)
        return name, stats
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", type=Path, default=Path("datasets/final-clean-2"))
    parser.add_argument("--output-dir", type=Path, default=Path("datasets/final-budget"))
    parser.add_argument("--tokenizer", type=Path, default=Path("training/tokenizers/Qwen2.5-Coder-7B-Instruct/tokenizer.json"))
    args = parser.parse_args()
    if args.output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing directory: {args.output_dir}")
    args.output_dir.mkdir(parents=True)
    manifest = json.loads((args.source_dir / "manifest.json").read_text(encoding="utf-8"))
    names = list(manifest["datasets"])
    jobs = [(name, str(args.source_dir / f"{name}-final.zip"), str(args.output_dir), str(args.tokenizer)) for name in names]
    stats = {}
    with ProcessPoolExecutor(max_workers=min(4, len(jobs))) as pool:
        for name, value in pool.map(process_one, jobs):
            stats[name] = value
            print(name, value, flush=True)
    for name, value in stats.items():
        entry = manifest["datasets"][name]
        entry["records"] = sum(value[split] for split in SPLITS)
        entry["splits"] = {split: value[split] for split in SPLITS}
        entry["token_count"] = {
            "measured_records": entry["records"],
            "minimum": None,
            "maximum": 2048,
            "average": None,
            "over_2048": 0,
            "tokenizer": "Qwen2.5-Coder-7B-Instruct tokenizer.json; chat-role serialization",
        }
        entry["budget_dropped"] = value["dropped_over_2048"]
    manifest["status"] = "candidate_pending_license_review"
    manifest["token_budget_policy"] = "Dropped every record whose Qwen chat-role token count exceeded 2,048."
    manifest["token_measurement"] = "completed_and_enforced"
    manifest["source_manifest"] = str(args.source_dir / "manifest.json")
    (args.output_dir / "license-review.json").write_bytes((args.source_dir / "license-review.json").read_bytes())
    (args.output_dir / "README.md").write_text(
        "# Final budget-compliant dataset candidates\n\n"
        "Each archive contains train/validation/test and every retained record is at most 2,048 Qwen tokens.\n\n"
        "See `manifest.json` for counts and `license-review.json` for the unresolved source-license review.\n",
        encoding="utf-8",
    )
    (args.output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"output_dir": str(args.output_dir), "status": manifest["status"]}, indent=2))


if __name__ == "__main__":
    main()
