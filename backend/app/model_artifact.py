"""Read-only inspection of local fine-tuning artifacts before llama.cpp use."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _result(path: Path, artifact_type: str, ready: bool, files: list[str], issues: list[str]) -> dict[str, Any]:
    return {
        "path": str(path),
        "artifact_type": artifact_type,
        "ready_for_llama_server": ready,
        "files": sorted(files),
        "issues": issues,
    }


_GGUF_SCALAR = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
_GGUF_STRING, _GGUF_ARRAY = 8, 9


def gguf_general_type(path: Path, max_keys: int = 64) -> str | None:
    """Return the GGUF ``general.type`` value ("model", "adapter", ...) from the header, or None."""
    import struct

    def read(stream, size):
        data = stream.read(size)
        if len(data) != size:
            raise ValueError("truncated GGUF header")
        return data

    def read_str(stream):
        (length,) = struct.unpack("<Q", read(stream, 8))
        if length > 1 << 20:
            raise ValueError("implausible GGUF string")
        return read(stream, length).decode("utf-8", "replace")

    def skip_value(stream, kind):
        if kind in _GGUF_SCALAR:
            read(stream, _GGUF_SCALAR[kind])
        elif kind == _GGUF_STRING:
            read_str(stream)
        elif kind == _GGUF_ARRAY:
            item_kind, count = struct.unpack("<IQ", read(stream, 12))
            for _ in range(count):
                skip_value(stream, item_kind)
        else:
            raise ValueError("unknown GGUF value type")

    try:
        with path.open("rb") as stream:
            if read(stream, 4) != b"GGUF":
                return None
            version, _tensors, kv_count = struct.unpack("<IQQ", read(stream, 20))
            if version < 2:
                return None
            for _ in range(min(kv_count, max_keys)):
                key = read_str(stream)
                (kind,) = struct.unpack("<I", read(stream, 4))
                if key == "general.type" and kind == _GGUF_STRING:
                    return read_str(stream)
                skip_value(stream, kind)
    except (OSError, ValueError, struct.error):
        return None
    return None


def _gguf_result(target: Path, gguf_file: Path, files: list[str]) -> dict[str, Any]:
    if gguf_general_type(gguf_file) == "adapter":
        return _result(target, "gguf_lora_adapter", False, [gguf_file.name],
                       ["GGUF LoRA adapter: load it with llama-server --lora next to its base model, not as -m."])
    return _result(target, "gguf", True, [gguf_file.name], [])


def inspect_model_artifact(path: str | Path) -> dict[str, Any]:
    """Classify a GGUF, HF checkpoint, or LoRA adapter without loading weights."""
    target = Path(path)
    if not target.exists():
        return _result(target, "missing", False, [], ["Artifact path does not exist."])

    if target.is_file():
        try:
            with target.open("rb") as stream:
                magic = stream.read(4)
        except OSError as error:
            return _result(target, "unreadable", False, [], [f"Cannot read artifact: {type(error).__name__}."])
        if magic == b"GGUF":
            return _gguf_result(target, target, [target.name])
        return _result(target, "unknown_file", False, [target.name], ["File is not a GGUF artifact."])

    files = [item.name for item in target.iterdir() if item.is_file()]
    gguf_files = [item for item in target.iterdir() if item.is_file() and item.suffix.lower() == ".gguf"]
    if len(gguf_files) == 1:
        try:
            with gguf_files[0].open("rb") as stream:
                magic = stream.read(4)
        except OSError as error:
            return _result(target, "unreadable", False, files, [f"Cannot read GGUF artifact: {type(error).__name__}."])
        if magic == b"GGUF":
            return _gguf_result(target, gguf_files[0], files)
    if len(gguf_files) > 1:
        return _result(target, "ambiguous_gguf", False, files, ["Directory contains multiple GGUF files; choose one explicitly."])

    has_adapter_config = (target / "adapter_config.json").is_file()
    has_adapter_weights = any(name.startswith("adapter_model") and name.endswith((".safetensors", ".bin")) for name in files)
    has_hf_config = (target / "config.json").is_file()
    has_hf_weights = any(name.endswith((".safetensors", ".bin")) and not name.startswith("adapter_model") for name in files)

    if has_adapter_config or has_adapter_weights:
        issues = ["LoRA adapter must be merged with its base model before GGUF conversion."]
        if not has_adapter_config:
            issues.append("adapter_config.json is missing.")
        if not has_adapter_weights:
            issues.append("Adapter weight file is missing.")
        return _result(target, "lora_adapter", False, files, issues)

    if has_hf_config or has_hf_weights:
        issues = ["HF checkpoint must be converted to GGUF before llama-server can load it."]
        if not has_hf_config:
            issues.append("config.json is missing.")
        if not has_hf_weights:
            issues.append("Model weight file is missing.")
        return _result(target, "huggingface_checkpoint", False, files, issues)

    return _result(target, "unknown_directory", False, files, ["Directory does not contain a recognized model artifact."])


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Inspect a fine-tuned model artifact without loading weights.")
    parser.add_argument("path")
    args = parser.parse_args()
    print(json.dumps(inspect_model_artifact(args.path), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
