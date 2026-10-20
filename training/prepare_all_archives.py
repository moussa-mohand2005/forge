"""Prepare all final dataset archives sequentially with a disk reserve."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

try:
    from training.prepare_training_archives import prepare_archive, _default_token_counter
except ModuleNotFoundError:  # direct execution from the training directory
    from prepare_training_archives import prepare_archive, _default_token_counter


def prepare_all(
    source_dir: Path,
    output_dir: Path,
    *,
    tokenizer_path: Path,
    max_tokens: int = 2048,
    reserve_gb: float = 8.0,
) -> dict[str, object]:
    if reserve_gb < 0:
        raise ValueError("reserve_gb must not be negative")
    sources = sorted(source_dir.glob("*-final.zip"))
    if not sources:
        raise FileNotFoundError(f"No *-final.zip archives found in {source_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    token_counter = _default_token_counter(tokenizer_path)
    results: list[dict[str, object]] = []
    reserve_bytes = int(reserve_gb * 1024**3)
    for source in sources:
        free_bytes = shutil.disk_usage(output_dir).free
        if free_bytes < reserve_bytes:
            raise RuntimeError(
                f"Stopping before {source.name}: free space {free_bytes / 1024**3:.2f} GiB "
                f"is below reserve {reserve_gb:.2f} GiB"
            )
        output = output_dir / source.name.replace("-final.zip", "-training-ready.zip")
        result = prepare_archive(source, output, max_tokens=max_tokens, token_counter=token_counter)
        results.append(result)
        free_after = shutil.disk_usage(output_dir).free
        results[-1]["free_gib_after"] = round(free_after / 1024**3, 2)
    return {
        "status": "passed",
        "source_dir": str(source_dir),
        "output_dir": str(output_dir),
        "max_tokens": max_tokens,
        "reserve_gb": reserve_gb,
        "archives": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--tokenizer-path", type=Path, required=True)
    parser.add_argument("--max-tokens", type=int, default=2048)
    parser.add_argument("--reserve-gb", type=float, default=8.0)
    args = parser.parse_args()
    result = prepare_all(
        args.source_dir,
        args.output_dir,
        tokenizer_path=args.tokenizer_path,
        max_tokens=args.max_tokens,
        reserve_gb=args.reserve_gb,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
