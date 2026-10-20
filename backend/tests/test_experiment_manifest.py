"""Real byte fixtures for experiment identity, invalidation and disclosure limits."""
import hashlib
import json
import os
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app import experiment_manifest as provenance


def gguf(path, template="{{ messages }}"):
    def string(value):
        data = value.encode()
        return struct.pack("<Q", len(data)) + data

    pairs = [
        ("general.architecture", 8, string("qwen2")),
        ("general.file_type", 4, struct.pack("<I", 15)),
        ("general.version", 8, string("v1")),
        ("tokenizer.ggml.model", 8, string("gpt2")),
        ("tokenizer.ggml.tokens", 9, struct.pack("<IQ", 8, 2) + string("a") + string("b")),
        ("tokenizer.chat_template", 8, string(template)),
    ]
    data = b"GGUF" + struct.pack("<IQQ", 3, 0, len(pairs))
    data += b"".join(string(key) + struct.pack("<I", kind) + value for key, kind, value in pairs)
    path.write_bytes(data)
    return data


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("FORGE_MODEL_PATH", raising=False)
    monkeypatch.delenv("FORGE_DATASET_MANIFEST", raising=False)
    monkeypatch.delenv("FORGE_MODEL_SERVER_PID", raising=False)
    monkeypatch.delenv("LLAMA_SERVER_URL", raising=False)


def test_actual_gguf_prompt_and_runtime_claim_separation(tmp_path):
    model = tmp_path / "weights.gguf"
    data = gguf(model)
    report = provenance.build_experiment_manifest(
        model_path=model, prompt="system only",
        inference_settings={"temperature": 0.25, "seed": 17, "api_key": "secret", "stop": ["secret"]},
        server_props={"model": "pretend-remote", "model_path": "C:/secret/weights.gguf", "n_ctx": 4096},
    )
    assert report["model"]["sha256"] == hashlib.sha256(data).hexdigest()
    assert report["model"]["size_bytes"] == len(data)
    meta = report["model"]["metadata"]
    assert meta["gguf_version"] == 3
    assert meta["quantization"] == "Q4_K_M"
    assert meta["version"] == "v1"
    assert meta["chat_template_sha256"] == hashlib.sha256(b"{{ messages }}").hexdigest()
    assert len(meta["tokenizer_sha256"]) == 64
    assert report["prompt"]["sha256"] == hashlib.sha256(b"system only").hexdigest()
    assert report["inference_settings"]["values"] == {"temperature": 0.25, "seed": 17}
    assert report["runtime"]["connection_status"] == "unverified"
    assert report["runtime"]["values"]["n_ctx"] == 4096
    outward = json.dumps(report, allow_nan=False)
    for secret in (str(tmp_path), "secret", "pretend-remote", "system only", "{{ messages }}"):
        assert secret not in outward
    matched = provenance.build_experiment_manifest(model_path=model, server_props={"model_sha256": hashlib.sha256(data).hexdigest()})
    assert matched["runtime"]["connection_status"] == "unverified"
    assert matched["runtime"]["reported_digest_matches_local_artifact"] is True


def test_dataset_hash_version_splits_and_safe_projection(tmp_path, monkeypatch):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"version": 1, "datasets": {"debugging": {"records": 3, "splits": {"train": 2, "test": 1}, "sources": ["C:/credentials/private.json"]}}}))
    monkeypatch.setenv("FORGE_DATASET_MANIFEST", str(manifest))
    first = provenance.build_experiment_manifest()
    assert first["dataset"]["sha256"] == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert first["dataset"]["summary"]["datasets"]["debugging"]["splits"] == {"train": 2, "test": 1}
    assert "credentials" not in json.dumps(first)
    manifest.write_text('{"version":2,"splits":{"train":4}}')
    second = provenance.build_experiment_manifest()
    assert second["dataset"]["summary"]["version"] == 2
    assert first["manifest_id"] != second["manifest_id"]
    manifest.write_text('{"version":"C:/private/token","splits":{"train":-1}}')
    invalid = provenance.build_experiment_manifest()["dataset"]
    assert invalid["summary"] is None and invalid["reason"]
    assert "private" not in json.dumps(invalid)


def test_cache_single_read_concurrent_and_same_size_restored_mtime(tmp_path, monkeypatch):
    model = tmp_path / "cached.gguf"
    gguf(model)
    original = provenance._hash_stream
    calls = []

    def counted(stream):
        calls.append(1)
        return original(stream)

    monkeypatch.setattr(provenance, "_hash_stream", counted)
    with ThreadPoolExecutor(max_workers=4) as pool:
        reports = list(pool.map(lambda _: provenance.build_experiment_manifest(model_path=model), range(8)))
    assert len(calls) == 1
    before = model.stat()
    gguf(model, "{{ changed! }}")  # same byte length
    os.utime(model, ns=(before.st_atime_ns, before.st_mtime_ns))
    changed = provenance.build_experiment_manifest(model_path=model)
    assert changed["model"]["sha256"] != reports[0]["model"]["sha256"]
    assert len(calls) == 2
    reports[0]["model"]["metadata"]["version"] = "poison"
    assert provenance.build_experiment_manifest(model_path=model)["model"]["metadata"]["version"] == "v1"


def test_missing_malformed_and_nonfinite_are_explicit(tmp_path):
    report = provenance.build_experiment_manifest(inference_settings={"temperature": float("nan")})
    assert report["model"]["sha256"] is None and report["model"]["reason"]
    assert report["prompt"]["sha256"] is None and report["prompt"]["reason"]
    assert report["runtime"]["connection_status"] == "unverified"
    assert report["environment"]["python"]
    json.dumps(report, allow_nan=False)
    broken = tmp_path / "broken.gguf"
    broken.write_bytes(b"GGUF\x03")
    model = provenance.build_experiment_manifest(model_path=broken)["model"]
    assert model["sha256"] == hashlib.sha256(b"GGUF\x03").hexdigest()
    assert model["metadata"] is None and model["metadata_reason"]


def test_actual_workspace_manifest_readonly():
    path = Path(__file__).resolve().parents[2] / "datasets" / "final-budget" / "manifest.json"
    if not path.is_file():
        pytest.skip("Workspace dataset manifest absent")
    before = path.stat()
    report = provenance.build_experiment_manifest(dataset_path=path)
    assert report["dataset"]["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert report["dataset"]["summary"]["version"] == 1
    assert "code-analysis" in report["dataset"]["summary"]["datasets"]
    assert path.stat().st_mtime_ns == before.st_mtime_ns


def test_env_artifact_and_fingerprints_follow_actual_inputs(tmp_path, monkeypatch):
    model = tmp_path / "env.gguf"
    gguf(model)
    monkeypatch.setenv("FORGE_MODEL_PATH", str(model))
    first = provenance.build_experiment_manifest(prompt="one", inference_settings={"temperature": 0.1})
    assert first["model"]["sha256"] == hashlib.sha256(model.read_bytes()).hexdigest()
    assert first == provenance.build_experiment_manifest(prompt="one", inference_settings={"temperature": 0.1})
    for kwargs in ({"prompt": "two", "inference_settings": {"temperature": 0.1}},
                   {"prompt": "one", "inference_settings": {"temperature": 0.2}}):
        assert provenance.build_experiment_manifest(**kwargs)["manifest_id"] != first["manifest_id"]
    mismatch = provenance.build_experiment_manifest(server_props={"model_sha256": "0" * 64})
    assert mismatch["runtime"]["connection_status"] == "unverified"
    raw = model.read_bytes().replace(b"gpt2", b"bpe2")
    model.write_bytes(raw)
    second = provenance.build_experiment_manifest()
    assert second["model"]["metadata"]["tokenizer_sha256"] != first["model"]["metadata"]["tokenizer_sha256"]


@pytest.mark.parametrize("text", ['[]', '{bad', '{"version":1,"version":2}',
                                      '{"splits":{"train":NaN}}', '{"version":"https://user:secret@host"}'])
def test_malformed_manifest_does_not_disclose_raw_data(tmp_path, text):
    path = tmp_path / "bad.json"
    path.write_text(text)
    report = provenance.build_experiment_manifest(dataset_path=path)
    assert report["dataset"]["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert report["dataset"]["summary"] is None
    assert report["dataset"]["reason"] == "invalid_or_unsafe_manifest"
    assert "secret" not in json.dumps(report)


def test_changing_file_is_never_cached_as_verified(tmp_path, monkeypatch):
    path = tmp_path / "racing.gguf"
    gguf(path)
    original = provenance._hash_stream

    def mutate(stream):
        digest = original(stream)
        with path.open("ab") as writer:
            writer.write(b"x")
        return digest

    monkeypatch.setattr(provenance, "_hash_stream", mutate)
    report = provenance.build_experiment_manifest(model_path=path)
    assert report["model"]["sha256"] is None
    assert report["model"]["reason"] == "artifact_changed_during_read"


@pytest.mark.parametrize("model_flag", ["-m", "--model", "--model="])
def test_real_local_process_model_and_listener_binding(tmp_path, monkeypatch, model_flag):
    psutil = pytest.importorskip("psutil")
    model = tmp_path / "served.gguf"
    gguf(model)
    # Windows venv python.exe can be a redirector: Popen.pid then identifies
    # the launcher, not the interpreter process that actually owns the socket.
    script = ("import socket,sys,os; s=socket.socket(); s.bind(('127.0.0.1',0)); "
              "s.listen(); print(os.getpid(),s.getsockname()[1],flush=True); sys.stdin.read()")
    args = [model_flag + str(model)] if model_flag.endswith("=") else [model_flag, str(model)]
    process = subprocess.Popen([sys.executable, "-u", "-c", script, *args],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        server_pid, port = map(int, process.stdout.readline().split())
        monkeypatch.setenv("LLAMA_SERVER_URL", f"http://127.0.0.1:{port}")
        if server_pid != process.pid:
            monkeypatch.setenv("FORGE_MODEL_SERVER_PID", str(process.pid))
            launcher = provenance.build_experiment_manifest(model_path=model)["runtime"]
            assert launcher["connection_status"] == "unverified", launcher
            assert launcher["reason"] == "process_not_listening_on_configured_endpoint", launcher
        monkeypatch.setenv("FORGE_MODEL_SERVER_PID", str(server_pid))
        server_process = psutil.Process(server_pid)
        expected_executable_sha256 = hashlib.sha256(Path(server_process.exe()).read_bytes()).hexdigest()
        report = provenance.build_experiment_manifest(model_path=model, server_props={"n_ctx": 4096})
        runtime = report["runtime"]
        assert runtime["connection_status"] == "matched_local_process", runtime
        assert runtime["reason"] == "localprocesslistensconfiguredendpoint_andmodelargmatchesverifiedartifact"
        assert runtime["local_process"]["pid"] == server_pid
        assert runtime["local_process"]["create_time"] == server_process.create_time()
        assert runtime["local_process"]["server_executable"]["sha256"] == expected_executable_sha256
        for secret in (str(tmp_path), script, str(model)):
            assert secret not in json.dumps(report)
        monkeypatch.setenv("LLAMA_SERVER_URL", "http://192.0.2.1:8080")
        assert provenance.build_experiment_manifest(model_path=model)["runtime"]["connection_status"] == "unverified"
        monkeypatch.setenv("LLAMA_SERVER_URL", f"http://127.0.0.1:{port + 1 if port < 65535 else port - 1}")
        assert provenance.build_experiment_manifest(model_path=model)["runtime"]["connection_status"] == "unverified"
        monkeypatch.setenv("LLAMA_SERVER_URL", f"http://127.0.0.1:{port}")
        other = tmp_path / "other.gguf"
        gguf(other)
        assert provenance.build_experiment_manifest(model_path=other)["runtime"]["connection_status"] == "unverified"
    finally:
        process.communicate(input="", timeout=10)
    assert provenance.build_experiment_manifest(model_path=model)["runtime"]["connection_status"] == "unverified"
