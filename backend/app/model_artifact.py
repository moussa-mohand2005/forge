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
            return _result(target, "gguf", True, [target.name], [])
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
            return _result(target, "gguf", True, [gguf_files[0].name], [])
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
