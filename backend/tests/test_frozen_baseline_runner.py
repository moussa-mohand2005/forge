"""Sidecar contracts: real frozen inputs and loopback-only synthetic HTTP replies."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "training/run_frozen_baseline.py"
BUNDLE = ROOT / "benchmarks/frozen-overlap-20261013"
MANIFEST = ROOT / "datasets/training-overlap-screened-20261013/manifest.json"


@pytest.fixture
def runner():
    if not SCRIPT.is_file():
        def missing(*args, **kwargs):
            pytest.fail("independent frozen baseline runner is not implemented")
        return SimpleNamespace(run=missing, infer_once=missing)
    spec = importlib.util.spec_from_file_location("frozen_baseline", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def frozen(tmp_path):
    bundle = tmp_path / "bundle"
    shutil.copytree(BUNDLE, bundle)
    manifest = tmp_path / "manifest.json"
    shutil.copyfile(MANIFEST, manifest)
    return bundle, manifest


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def outcomes(output):
    return [json.loads(line) for line in (output / "outcomes.jsonl").read_text(encoding="utf-8").splitlines()]


def config(endpoint):
    return {
        "endpoint": endpoint,
        "model_identity": {"model": "synthetic-stub", "artifact_sha256": "a" * 64,
                           "revision": "test-revision"},
        "runtime_provenance": {"runtime": "http-test-stub", "version": "1",
                               "device": "cpu", "dtype": "not-applicable",
                               "quantization": "none"},
        "timeout_seconds": 2,
    }


@contextmanager
def server(reply):
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            received.append((self.path, raw))
            code, body = reply(len(received))
            self.send_response(code)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}/v1/chat/completions", received
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()


GOOD = json.dumps({"model": "stub-reported", "choices": [{"index": 0,
    "message": {"role": "assistant", "content": "synthetic response"},
    "finish_reason": "length"}], "usage": {"prompt_tokens": 12,
    "completion_tokens": 512, "total_tokens": 524}}).encode()


def test_preflight_real_candidate_no_network(runner, tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("preflight attempted HTTP")
    monkeypatch.setattr(runner, "infer_once", forbidden)
    output = tmp_path / "prepared"
    result = runner.run(BUNDLE, MANIFEST, output)
    assert result["status"] == "prepared"
    assert result["denominator"] == 80
    assert result["baseline_executed"] is False
    assert result["semantic_ground_truth"] is False
    assert result["security_score"] is None
    assert result["code_analysis_status"] == "pending_review"
    prepared = read_json(output / "prepared.json")
    assert prepared["manifest_sha256"] == "aa924c323632bdd3265b62263515618c3c60678f9829a69d46771f86ecca4392"
    assert prepared["generation"] == {"seed": 42, "temperature": 0, "max_tokens": 512}
    assert len(prepared["cases"]) == 80
    assert not (output / "outcomes.jsonl").exists()
    assert list(tmp_path.iterdir()) == [output]


@pytest.mark.parametrize("target", ["samples", "lock", "manifest"])
def test_rejects_tampering_before_publishing(runner, frozen, tmp_path, target):
    bundle, manifest = frozen
    path = {"samples": bundle / "samples.jsonl", "lock": bundle / "lock.json",
            "manifest": manifest}[target]
    path.write_bytes(path.read_bytes() + b" ")
    output = tmp_path / "output"
    with pytest.raises(ValueError, match="SHA|hash|binding"):
        runner.run(bundle, manifest, output)
    assert not output.exists()


def test_rejects_joint_lock_sample_rewrite(runner, frozen, tmp_path):
    bundle, manifest = frozen
    samples = bundle / "samples.jsonl"
    samples.write_bytes(samples.read_bytes().replace(b"software engineering", b"software ENGINEERING", 1))
    lock = read_json(bundle / "lock.json")
    lock["samples_sha256"] = hashlib.sha256(samples.read_bytes()).hexdigest()
    (bundle / "lock.json").write_text(json.dumps(lock), encoding="utf-8")
    with pytest.raises(ValueError):
        runner.run(bundle, manifest, tmp_path / "output")


def test_refuses_existing_output_without_modification(runner, tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    (output / "keep").write_bytes(b"unchanged")
    with pytest.raises(FileExistsError):
        runner.run(BUNDLE, MANIFEST, output)
    assert (output / "keep").read_bytes() == b"unchanged"
    assert len(list(output.iterdir())) == 1


@pytest.mark.parametrize("mutation", ["identity", "runtime", "remote", "budget", "timeout", "mode"])
def test_invalid_inference_config_never_publishes(runner, tmp_path, mutation):
    cfg = config("http://127.0.0.1:1/v1/chat/completions")
    mode = "http"
    if mutation == "identity":
        cfg["model_identity"] = {"model": "label-only"}
    elif mutation == "runtime":
        cfg["runtime_provenance"] = {}
    elif mutation == "remote":
        cfg["endpoint"] = "https://example.com/v1/chat/completions"
    elif mutation == "budget":
        cfg["generation"] = {"max_tokens": 0}
    elif mutation == "timeout":
        cfg["timeout_seconds"] = float("nan")
    else:
        mode = "automatic"
    with pytest.raises(ValueError):
        runner.run(BUNDLE, MANIFEST, tmp_path / "output", mode=mode, config=cfg)
    assert not (tmp_path / "output").exists()


def test_http_exact_messages_raw_evidence_and_shared_budget(runner, tmp_path):
    output = tmp_path / "output"
    with server(lambda n: (200, GOOD)) as (endpoint, received):
        cfg = config(endpoint)
        result = runner.run(BUNDLE, MANIFEST, output, mode="http", config=cfg)
    samples = [json.loads(line) for line in (BUNDLE / "samples.jsonl").read_text(encoding="utf-8").splitlines()]
    rows = outcomes(output)
    assert len(received) == len(rows) == result["denominator"] == 80
    for sample, (path, raw), row in zip(samples, received, rows):
        request = json.loads(raw)
        assert path == "/v1/chat/completions"
        assert request == {"model": "synthetic-stub", "messages": sample["inference_messages"],
                           "seed": 42, "temperature": 0, "max_tokens": 512, "stream": False}
        assert all(set(message) == {"role", "content"} for message in request["messages"])
        assert row["request_sha256"] == hashlib.sha256(raw).hexdigest()
        assert base64.b64decode(row["raw_response_base64"]) == GOOD
        assert row["usage"]["completion_tokens"] == 512
        assert row["finish_reason"] == "length" and row["truncated"] is True
        assert row["input_truncated"] is False
        assert row["latency_seconds"] >= 0
        assert row["model_identity"] == cfg["model_identity"]
        assert row["run_id"] == result["run_id"]
        assert row["response_model"] == "stub-reported"
    assert result["status"] == "completed"
    assert result["operational_metrics"]["success_rate"] == 1
    assert result["operational_metrics"]["truncated_count"] == 80
    assert result["security_score"] is None


@pytest.mark.parametrize("code,body,error", [
    (429, b'{"error":"busy"}', "http_error"),
    (200, b"not json", "malformed_response"),
    (200, b'{"choices":[]}', "malformed_response"),
    (200, b'{"choices":[{"message":{"content":7},"finish_reason":"stop"}]}', "malformed_response"),
    (302, b"redirect forbidden", "http_error"),
])
def test_errors_retained_no_retry_full_denominator(runner, tmp_path, code, body, error):
    output = tmp_path / "output"
    with server(lambda n: (code, body) if n == 1 else (200, GOOD)) as (endpoint, received):
        result = runner.run(BUNDLE, MANIFEST, output, mode="http", config=config(endpoint))
    rows = outcomes(output)
    assert len(received) == 80
    assert rows[0]["status"] == "error" and rows[0]["error"]["type"] == error
    assert base64.b64decode(rows[0]["raw_response_base64"]) == body
    assert result["denominator"] == 80
    assert result["operational_metrics"]["error_count"] == 1
    assert result["operational_metrics"]["success_rate"] == 79 / 80


def test_timeout_recorded_and_remaining_cases_continue(runner, tmp_path):
    def reply(n):
        if n == 1:
            time.sleep(0.15)
        return 200, GOOD
    with server(reply) as (endpoint, received):
        cfg = config(endpoint)
        cfg["timeout_seconds"] = 0.05
        result = runner.run(BUNDLE, MANIFEST, tmp_path / "output", mode="http", config=cfg)
    assert len(received) == 80
    assert outcomes(tmp_path / "output")[0]["error"]["type"] == "timeout"
    assert result["denominator"] == 80
    assert result["operational_metrics"]["error_count"] >= 1


def test_cancellation_preserves_flushed_progress_and_all_outcomes(runner, tmp_path, monkeypatch):
    output = tmp_path / "output"
    original = runner.infer_once
    count = 0
    def interrupt(*args, **kwargs):
        nonlocal count
        count += 1
        if count == 2:
            assert len(outcomes(output)) == 1
            assert read_json(output / "summary.json")["status"] == "running"
            raise KeyboardInterrupt
        return original(*args, **kwargs)
    monkeypatch.setattr(runner, "infer_once", interrupt)
    with server(lambda n: (200, GOOD)) as (endpoint, received):
        result = runner.run(BUNDLE, MANIFEST, output, mode="http", config=config(endpoint))
    rows = outcomes(output)
    assert len(received) == 1 and len(rows) == 80
    assert rows[0]["status"] == "success"
    assert rows[1]["status"] == "cancelled"
    assert all(row["status"] == "not_attempted" for row in rows[2:])
    assert result["status"] == "cancelled" and result["denominator"] == 80
    assert result["operational_metrics"]["success_rate"] == 1 / 80


def test_runtime_failure_preserves_prior_success(runner, tmp_path, monkeypatch):
    original = runner.infer_once
    count = 0
    def fail(*args, **kwargs):
        nonlocal count
        count += 1
        if count == 1:
            return original(*args, **kwargs)
        raise RuntimeError("synthetic runner failure")
    monkeypatch.setattr(runner, "infer_once", fail)
    with server(lambda n: (200, GOOD)) as (endpoint, received):
        result = runner.run(BUNDLE, MANIFEST, tmp_path / "output", mode="http", config=config(endpoint))
    rows = outcomes(tmp_path / "output")
    assert result["status"] == "failed" and result["denominator"] == 80
    assert rows[0]["status"] == "success"
    assert rows[1]["error"]["type"] == "runner_error"
    assert len(received) == 1
    assert len(rows) == 80
    assert all(row["status"] == "not_attempted" for row in rows[2:])


def test_custom_budget_revision_identity_and_unknown_cutoff(runner, tmp_path):
    body = b'{"choices":[{"message":{"content":"ok"},"finish_reason":null}]}'
    with server(lambda n: (200, body)) as (endpoint, received):
        cfg = config(endpoint)
        cfg["model_identity"] = {"model": "stub", "revision": "explicit-local-revision"}
        cfg["generation"] = {"seed": 9, "temperature": 0.2, "max_tokens": 17}
        runner.run(BUNDLE, MANIFEST, tmp_path / "output", mode="http", config=cfg)
    assert all(json.loads(raw)["max_tokens"] == 17 for _, raw in received)
    row = outcomes(tmp_path / "output")[0]
    assert row["usage"] is None and row["truncated"] is None
    assert row["finish_reason"] is None


def test_atomic_preflight_failure_does_not_publish(runner, tmp_path, monkeypatch):
    def fail_write(*args, **kwargs):
        raise OSError("synthetic staging failure")
    monkeypatch.setattr(runner, "_write_json", fail_write)
    with pytest.raises(OSError, match="staging failure"):
        runner.run(BUNDLE, MANIFEST, tmp_path / "output")
    assert list(tmp_path.iterdir()) == []


def test_connection_refusal_records_transport_error(runner):
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        # Bound but not listening: connections are refused without external traffic.
        endpoint = f"http://127.0.0.1:{reserved.getsockname()[1]}/v1/chat/completions"
        result = runner.infer_once(endpoint, b"{}", 2)
    assert result["error"]["type"] == "transport_error"
    assert result["raw_response_base64"] is None


@pytest.mark.parametrize("body,finish,truncated", [
    (b'{"choices":[{"message":{"content":7},"finish_reason":"length"}],"usage":{"completion_tokens":512}}', "length", True),
    (b'{"choices":[{"message":{"content":"ok"},"finish_reason":"vendor-unknown"}]}', "vendor-unknown", None),
])
def test_finish_evidence_survives_malformed_content_and_unknown_reason(runner, tmp_path, body, finish, truncated):
    with server(lambda n: (200, body)) as (endpoint, received):
        runner.run(BUNDLE, MANIFEST, tmp_path / "output", mode="http", config=config(endpoint))
    row = outcomes(tmp_path / "output")[0]
    assert row["finish_reason"] == finish
    assert row["truncated"] is truncated
    if finish == "length":
        assert row["status"] == "error"
        assert row["usage"]["completion_tokens"] == 512


def test_incomplete_http_body_cannot_be_success(runner):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Length", str(len(GOOD) + 10))
            self.end_headers()
            self.wfile.write(GOOD)
            self.close_connection = True

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        result = runner.infer_once(f"http://127.0.0.1:{httpd.server_port}/v1/chat/completions", b"{}", 2)
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()
    assert base64.b64decode(result["raw_response_base64"]) == GOOD
    assert result["error"]["type"] == "transport_error"


def test_cli_default_is_preflight_and_http_requires_config(tmp_path):
    result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--output", str(tmp_path / "prepared")],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["baseline_executed"] is False
    result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--mode", "http", "--output", str(tmp_path / "http")],
                            capture_output=True, text=True)
    assert result.returncode == 2
    assert not (tmp_path / "http").exists()
