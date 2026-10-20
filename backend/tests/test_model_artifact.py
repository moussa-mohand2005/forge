import json

from app.model_artifact import inspect_model_artifact


def test_inspects_gguf_magic_as_runtime_ready(tmp_path):
    path = tmp_path / "model.gguf"
    path.write_bytes(b"GGUF" + b"\x00" * 32)

    result = inspect_model_artifact(path)

    assert result["artifact_type"] == "gguf"
    assert result["ready_for_llama_server"] is True
    assert result["issues"] == []


def test_detects_lora_adapter_as_not_runtime_ready(tmp_path):
    (tmp_path / "adapter_config.json").write_text(json.dumps({"peft_type": "LORA"}), encoding="utf-8")
    (tmp_path / "adapter_model.safetensors").write_bytes(b"weights")

    result = inspect_model_artifact(tmp_path)

    assert result["artifact_type"] == "lora_adapter"
    assert result["ready_for_llama_server"] is False
    assert "merge" in " ".join(result["issues"]).lower()


def test_detects_huggingface_checkpoint(tmp_path):
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    (tmp_path / "model.safetensors").write_bytes(b"weights")

    result = inspect_model_artifact(tmp_path)

    assert result["artifact_type"] == "huggingface_checkpoint"
    assert result["ready_for_llama_server"] is False


def test_detects_gguf_inside_export_directory(tmp_path):
    (tmp_path / "converted.gguf").write_bytes(b"GGUF" + b"\x00" * 8)

    result = inspect_model_artifact(tmp_path)

    assert result["artifact_type"] == "gguf"
    assert result["ready_for_llama_server"] is True
    assert result["files"] == ["converted.gguf"]


def test_rejects_missing_artifact(tmp_path):
    result = inspect_model_artifact(tmp_path / "missing")

    assert result["artifact_type"] == "missing"
    assert result["ready_for_llama_server"] is False
