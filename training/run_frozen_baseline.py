"""Independent frozen-candidate sidecar; preflight by default, explicit local HTTP mode.

Standard library only. No model loading, tokenization, reference scoring, retries,
or continuation. See docs/frozen-baseline-runner-20261013.md for the artifact contract.
"""
import argparse
import base64
from collections import Counter
from datetime import datetime, timezone
import hashlib
import http.client
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import socket
import tempfile
import time
from urllib.parse import urlsplit
import uuid

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_SHA256 = "aa924c323632bdd3265b62263515618c3c60678f9829a69d46771f86ecca4392"
LOCK_SHA256 = "df41363d3a87c34bf5d9b3dd17052ce85c52e1fea93f1b4bec83b54b43872f77"
SAMPLES_SHA256 = "f6a0d81c5980438c0c1746d921e39982ec74b92d9fc79bcdb221b007e6d280eb"
DEFAULT_GENERATION = {"seed": 42, "temperature": 0, "max_tokens": 512}


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _utc():
    return datetime.now(timezone.utc).isoformat()


def _write_json(path, value):
    """Durable, atomic replacement of one JSON snapshot in our owned directory."""
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("xb") as stream:
        stream.write(_json_bytes(value) + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _append(path, value):
    with path.open("ab") as stream:
        stream.write(_json_bytes(value) + b"\n")
        stream.flush()
        os.fsync(stream.fileno())


def _frozen(bundle, manifest):
    # Read exactly once, validate and consume these private byte snapshots.
    lock_raw = (bundle / "lock.json").read_bytes()
    samples_raw = (bundle / "samples.jsonl").read_bytes()
    manifest_raw = manifest.read_bytes()
    for label, raw, expected in (("lock", lock_raw, LOCK_SHA256),
                                 ("samples", samples_raw, SAMPLES_SHA256),
                                 ("manifest", manifest_raw, MANIFEST_SHA256)):
        if _sha(raw) != expected:
            raise ValueError(f"{label} SHA256 binding mismatch")
    lock = json.loads(lock_raw)
    if (lock["manifest_sha256"] != MANIFEST_SHA256
            or lock["samples_sha256"] != _sha(samples_raw)
            or lock["semantic_ground_truth"] is not False
            or lock["eligibility_status"] != "pending_review"):
        raise ValueError("Invalid frozen lock binding/status")
    samples = [json.loads(line) for line in samples_raw.decode("utf-8").splitlines()]
    by_dataset = {}
    for sample in samples:
        name, rid = sample["dataset"], sample["record_id"]
        if name not in lock["datasets"] or sample["row"]["split"] != "test":
            raise ValueError("Invalid frozen dataset/split")
        messages = sample["inference_messages"]
        if (not isinstance(messages, list) or len(messages) != 2
                or [m.get("role") for m in messages] != ["system", "user"]
                or any(set(m) != {"role", "content"} or not isinstance(m["content"], str)
                       for m in messages)
                or messages != sample["row"]["messages"][:2]
                or rid != sample["row"]["record_id"]
                or sample["eligibility_status"] != "pending_review"):
            raise ValueError("Invalid frozen inference messages/identity")
        by_dataset.setdefault(name, []).append(rid)
    for name, info in lock["datasets"].items():
        ids = by_dataset.get(name, [])
        if (ids != info["selected_record_ids"] or len(set(ids)) != len(ids)
                or len(ids) != info["selected"] or len(ids) != info["denominator"]):
            raise ValueError("Frozen sample selection/denominator mismatch")
    return lock, samples


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def _configuration(mode, config):
    if mode not in ("preflight", "http"):
        raise ValueError("mode must be preflight or http")
    if config is None:
        if mode == "http":
            raise ValueError("http mode requires explicit model/runtime configuration")
        return {"generation": dict(DEFAULT_GENERATION)}
    # Snapshot caller's configuration; only explicitly supported settings apply.
    cfg = json.loads(_json_bytes(config))
    if not isinstance(cfg, dict) or set(cfg) - {
            "endpoint", "model_identity", "runtime_provenance", "generation", "timeout_seconds"}:
        raise ValueError("Unknown configuration fields")
    identity = cfg.get("model_identity", {})
    if not isinstance(identity, dict) or not _nonempty(identity.get("model")):
        raise ValueError("model_identity.model required")
    artifact = identity.get("artifact_sha256")
    revision = identity.get("revision")
    if artifact is not None and (not isinstance(artifact, str)
                                 or not re.fullmatch(r"[0-9a-fA-F]{64}", artifact)):
        raise ValueError("artifact_sha256 must be a SHA256 hex digest")
    if revision is not None and not _nonempty(revision):
        raise ValueError("revision must be explicit and nonempty")
    if artifact is None and revision is None:
        raise ValueError("model identity requires artifact_sha256 or revision")
    runtime = cfg.get("runtime_provenance", {})
    if not isinstance(runtime, dict) or any(not _nonempty(runtime.get(key)) for key in
            ("runtime", "version", "device", "dtype", "quantization")):
        raise ValueError("Explicit runtime/version/device/dtype/quantization provenance required")
    generation = cfg.get("generation", {})
    if not isinstance(generation, dict) or set(generation) - set(DEFAULT_GENERATION):
        raise ValueError("Only seed, temperature, max_tokens generation settings supported")
    generation = {**DEFAULT_GENERATION, **generation}
    if (type(generation["seed"]) is not int or type(generation["max_tokens"]) is not int
            or generation["max_tokens"] <= 0
            or type(generation["temperature"]) not in (int, float)
            or not math.isfinite(generation["temperature"]) or generation["temperature"] < 0):
        raise ValueError("Invalid generation budget")
    cfg["generation"] = generation
    timeout = cfg.get("timeout_seconds", 60)
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout_seconds must be positive and finite")
    cfg["timeout_seconds"] = timeout
    endpoint = cfg.get("endpoint")
    if not isinstance(endpoint, str):
        raise ValueError("Explicit loopback HTTP endpoint required")
    url = urlsplit(endpoint)
    try:
        local = url.hostname == "localhost" or ipaddress.ip_address(url.hostname).is_loopback
        port = url.port
    except (ValueError, TypeError):
        raise ValueError("Endpoint must use a loopback address") from None
    if (url.scheme != "http" or not local or url.username is not None or url.password is not None
            or url.query or url.fragment or not url.path.endswith("/chat/completions")
            or port == 0):
        raise ValueError("Only local HTTP chat/completions endpoints without credentials/query supported")
    return cfg


def infer_once(endpoint, payload, timeout):
    """One local request: no proxies, redirects, retries or implicit continuation.

    Return transport evidence even on non-2xx, timeout or an incomplete body.
    """
    url = urlsplit(endpoint)
    host = "127.0.0.1" if url.hostname == "localhost" else url.hostname
    connection = http.client.HTTPConnection(host, url.port or 80, timeout=timeout)
    result = {"http_status": None, "response_headers": [], "raw_response_base64": None,
              "raw_response_text": None, "error": None}
    body = bytearray()
    try:
        connection.request("POST", url.path, body=payload,
                           headers={"Content-Type": "application/json", "Accept": "application/json"})
        response = connection.getresponse()
        result["http_status"] = response.status
        result["response_headers"] = response.getheaders()
        # read1 retains already received body chunks if a later read times out.
        while True:
            chunk = response.read1(65536)
            if not chunk:
                break
            body.extend(chunk)
        if response.length not in (None, 0):
            raise http.client.IncompleteRead(bytes(body), response.length)
        if not 200 <= response.status < 300:
            result["error"] = {"type": "http_error", "message": f"HTTP {response.status}"}
    except (TimeoutError, socket.timeout) as exc:
        result["error"] = {"type": "timeout", "message": str(exc)}
    except (OSError, http.client.HTTPException) as exc:
        result["error"] = {"type": "transport_error", "message": str(exc)}
    finally:
        connection.close()
    if body or result["http_status"] is not None:
        result["raw_response_base64"] = base64.b64encode(body).decode("ascii")
        result["raw_response_text"] = body.decode("utf-8", errors="replace")
    return result


def _response(result):
    evidence = {**result, "response_json": None, "response_model": None,
                "usage": None, "finish_reason": None, "truncated": None, "content": None}
    try:
        if result["raw_response_base64"] is None:
            raise ValueError("No response body")
        raw = base64.b64decode(result["raw_response_base64"]).decode("utf-8")
        parsed = json.loads(raw, parse_constant=lambda s: (_ for _ in ()).throw(ValueError(s)))
        evidence["response_json"] = parsed
        if isinstance(parsed, dict):
            evidence["usage"] = parsed.get("usage")
            evidence["response_model"] = parsed.get("model")
        if evidence["error"] is not None:
            return evidence
        choices = parsed["choices"]
        if not isinstance(choices, list) or len(choices) != 1:
            raise ValueError("Expected exactly one choice")
        choice = choices[0]
        finish = choice["finish_reason"]
        evidence["finish_reason"] = finish
        if finish in ("length", "max_tokens"):
            evidence["truncated"] = True
        elif finish in ("stop", "content_filter", "tool_calls", "function_call"):
            evidence["truncated"] = False
        content = choice["message"]["content"]
        if not isinstance(content, str) or (finish is not None and not isinstance(finish, str)):
            raise ValueError("Invalid content/finish_reason")
        evidence["content"] = content
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        if evidence["error"] is None:
            evidence["error"] = {"type": "malformed_response", "message": str(exc)}
    return evidence


def _metrics(rows, denominator):
    counts = Counter(row["status"] for row in rows)
    return {"success_count": counts["success"], "error_count": counts["error"],
            "cancelled_count": counts["cancelled"], "not_attempted_count": counts["not_attempted"],
            "recorded_count": len(rows), "success_rate": counts["success"] / denominator,
            "truncated_count": sum(row.get("truncated") is True for row in rows),
            "unknown_truncation_count": sum(row.get("truncated") is None for row in rows),
            "total_latency_seconds": sum(row.get("latency_seconds") or 0 for row in rows)}


def run(bundle_dir, manifest_path, output, *, mode="preflight", config=None):
    """Validate and publish a preflight; optionally execute an explicit local HTTP run.

    Normal case errors continue. Cancellation/internal failure retain every selected
    case in the denominator, with explicit unattempted outcomes. A hard process kill
    leaves the last durable summary/events/outcomes available; no automatic resume.
    """
    output = Path(output).absolute()
    if os.path.lexists(output):
        raise FileExistsError(f"Refusing existing output: {output}")
    cfg = _configuration(mode, config)
    lock, samples = _frozen(Path(bundle_dir), Path(manifest_path))
    run_id = str(uuid.uuid4())
    identity = cfg.get("model_identity")
    run_identity = {"run_id": run_id, "mode": mode, "model_identity": identity,
                    "runtime_provenance": cfg.get("runtime_provenance"),
                    "config_sha256": _sha(_json_bytes(cfg)),
                    "runner_sha256": _sha(Path(__file__).read_bytes()),
                    "manifest_sha256": MANIFEST_SHA256, "lock_sha256": LOCK_SHA256,
                    "samples_sha256": SAMPLES_SHA256}
    requests = []
    cases = []
    for sample in samples:
        payload = _json_bytes({"model": identity["model"] if identity else None,
                               "messages": sample["inference_messages"],
                               **cfg["generation"], "stream": False}) if identity else None
        requests.append(payload)
        cases.append({"dataset": sample["dataset"], "record_id": sample["record_id"],
                      "eligibility_status": sample["eligibility_status"],
                      "request_sha256": _sha(payload) if payload else None,
                      "messages_sha256": _sha(_json_bytes(sample["inference_messages"]))})
    prepared = {**run_identity, "run_identity": run_identity, "created_at": _utc(),
                "status": "prepared", "baseline_executed": False,
                "semantic_ground_truth": False, "eligibility_status": "pending_review",
                "code_analysis_status": "pending_review", "security_score": None,
                "metric_scope": "operational only; no correctness or security evaluation",
                "identity_verification": "user supplied; server model/artifact bytes not verified",
                "token_budget_equivalence": "not established; no tokenizer loaded or recount",
                "input_truncated": False, "generation": cfg["generation"],
                "config": cfg, "denominator": len(samples),
                "dataset_denominators": {name: info["denominator"] for name, info in lock["datasets"].items()},
                "cases": cases}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".frozen-baseline-", dir=output.parent) as temporary:
        stage = Path(temporary) / "artifact"
        stage.mkdir()
        _write_json(stage / "prepared.json", prepared)
        _write_json(stage / "summary.json", {k: v for k, v in prepared.items() if k != "cases"})
        if os.path.lexists(output):
            raise FileExistsError(f"Refusing existing output: {output}")
        # Windows rename refuses even an empty existing destination directory.
        stage.rename(output)
    if mode == "preflight":
        return {k: v for k, v in prepared.items() if k != "cases"}
    rows = []
    summary = {k: v for k, v in prepared.items() if k != "cases"}
    summary.update(status="running", started_at=_utc())
    _write_json(output / "summary.json", summary)
    terminal = "completed"
    for index, (case, payload) in enumerate(zip(cases, requests)):
        row = {**case, "run_id": run_id, "run_identity": run_identity,
               "model_identity": identity, "generation": cfg["generation"],
               "input_truncated": False, "usage": None, "finish_reason": None,
               "truncated": None, "latency_seconds": None, "http_status": None,
               "raw_response_base64": None, "raw_response_text": None, "error": None}
        started = time.monotonic()
        try:
            _append(output / "events.jsonl", {"event": "request_started", "at": _utc(),
                                               "case_index": index, **case, "run_id": run_id})
            summary["baseline_executed"] = True
            row.update(_response(infer_once(cfg["endpoint"], payload, cfg["timeout_seconds"])))
            row["status"] = "error" if row["error"] else "success"
        except KeyboardInterrupt:
            terminal = "cancelled"
            row.update(status="cancelled", error={"type": "cancelled", "message": "KeyboardInterrupt"})
        except Exception as exc:
            terminal = "failed"
            row.update(status="error", error={"type": "runner_error", "message": str(exc)})
        row["latency_seconds"] = time.monotonic() - started
        _append(output / "outcomes.jsonl", row)
        rows.append(row)
        if terminal != "completed":
            for remaining in cases[index + 1:]:
                skipped = {**remaining, "run_id": run_id, "run_identity": run_identity,
                           "model_identity": identity, "generation": cfg["generation"],
                           "status": "not_attempted", "error": {"type": terminal,
                           "message": "Run terminated before this case"}, "input_truncated": False,
                           "raw_response_base64": None, "usage": None, "finish_reason": None,
                           "truncated": None, "latency_seconds": None}
                _append(output / "outcomes.jsonl", skipped)
                rows.append(skipped)
        summary["operational_metrics"] = _metrics(rows, len(samples))
        _write_json(output / "summary.json", summary)
        if terminal != "completed":
            break
    summary.update(status=terminal, finished_at=_utc())
    _write_json(output / "summary.json", summary)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=ROOT / "benchmarks/frozen-overlap-20261013")
    parser.add_argument("--manifest", type=Path, default=ROOT / "datasets/training-overlap-screened-20261013/manifest.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mode", choices=("preflight", "http"), default="preflight")
    parser.add_argument("--config", type=Path, help="Explicit local HTTP model/runtime JSON configuration")
    args = parser.parse_args(argv)
    try:
        cfg = json.loads(args.config.read_text(encoding="utf-8")) if args.config else None
        result = run(args.bundle, args.manifest, args.output, mode=args.mode, config=cfg)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"frozen baseline: {exc}\n")
    print(json.dumps({key: result[key] for key in ("run_id", "status", "denominator", "baseline_executed")}))
    if result["status"] == "cancelled":
        return 130
    if result["status"] == "failed" or result.get("operational_metrics", {}).get("error_count", 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
