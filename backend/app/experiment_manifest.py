"""Local evidence for section 10. No network calls or request-path resolution.

Paths are trusted backend configuration or explicit offline caller arguments.
Never forward API request fields as model_path/dataset_path. server_props is a
backend-observed runtime snapshot, not completion response.model text.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.metadata
import ipaddress
import json
import math
import os
import platform
import re
import stat
import struct
import threading
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urlsplit


_LOCK = threading.RLock()
_CACHE = OrderedDict()
_MAX_CACHE = 16
_MAX_MANIFEST = 4 * 1024 * 1024
_MAX_HEADER = 128 * 1024 * 1024
_SAFE_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+ -]{0,127}\Z")
_SHA256 = re.compile(r"[0-9a-fA-F]{64}\Z")
_SETTING_TYPES = {
    "temperature": float, "top_p": float, "top_k": int, "min_p": float,
    "seed": int, "max_tokens": int, "n_predict": int, "n_ctx": int,
    "repeat_penalty": float, "frequency_penalty": float,
    "presence_penalty": float, "stream": bool, "n_threads": int,
    "n_gpu_layers": int, "context_limit": int,
}
_FILE_TYPES = {0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 7: "Q8_0",
               8: "Q5_0", 9: "Q5_1", 10: "Q2_K", 11: "Q3_K_S",
               12: "Q3_K_M", 13: "Q3_K_L", 14: "Q4_K_S", 15: "Q4_K_M",
               16: "Q5_K_S", 17: "Q5_K_M", 18: "Q6_K", 32: "BF16"}


def _json_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _label(value):
    return value if isinstance(value, str) and _SAFE_LABEL.fullmatch(value) else None


def _settings(value):
    safe = {}
    if not isinstance(value, dict):
        return safe
    for key, kind in _SETTING_TYPES.items():
        item = value.get(key)
        if kind is bool and type(item) is bool:
            safe[key] = item
        elif kind is int and type(item) is int and abs(item) <= 2**63 - 1:
            safe[key] = item
        elif kind is float and type(item) in (int, float) and abs(item) <= 1e12 and math.isfinite(item):
            safe[key] = item
    return safe


def _stat_key(info):
    base = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    return base if os.name == "nt" else base + (info.st_ctime_ns,)


def _handle_key(stream):
    info = os.fstat(stream.fileno())
    key = _stat_key(info)
    if os.name == "nt":
        # Windows st_ctime can mean creation time and differs between stat and
        # fstat. NTFS ChangeTime also catches writes followed by restored mtime.
        import ctypes
        import msvcrt
        from ctypes import wintypes

        class BasicInfo(ctypes.Structure):
            _fields_ = [(name, ctypes.c_longlong) for name in
                        ("creation", "access", "write", "change")] + [("attributes", wintypes.DWORD)]

        get_info = ctypes.WinDLL("kernel32", use_last_error=True).GetFileInformationByHandleEx
        get_info.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        get_info.restype = wintypes.BOOL
        basic = BasicInfo()
        if not get_info(msvcrt.get_osfhandle(stream.fileno()), 0, ctypes.byref(basic), ctypes.sizeof(basic)):
            raise OSError("change_time_unavailable")
        key += (basic.change,)
    return key


def _hash_stream(stream):
    digest = hashlib.sha256()
    while chunk := stream.read(1024 * 1024):
        digest.update(chunk)
    return digest.hexdigest()


class _Header:
    """Bounded GGUF v2/v3 little-endian metadata reader; never load tensors."""

    def __init__(self, stream):
        self.stream = stream
        self.remaining = _MAX_HEADER

    def read(self, count, digest=None):
        if count < 0 or count > self.remaining:
            raise ValueError("header_limit")
        self.remaining -= count
        data = self.stream.read(count)
        if len(data) != count:
            raise ValueError("truncated_header")
        if digest is not None:
            digest.update(data)
        return data

    def number(self, fmt, digest=None):
        return struct.unpack("<" + fmt, self.read(struct.calcsize("<" + fmt), digest))[0]

    def string(self, digest=None, capture=True):
        length = self.number("Q", digest)
        if capture:
            if length > 1024 * 1024:
                raise ValueError("string_limit")
            return self.read(length, digest).decode("utf-8")
        while length:
            size = min(length, 65536)
            self.read(size, digest)
            length -= size
        return None

    def value(self, kind, digest=None, capture=False):
        formats = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i",
                   6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
        if kind in formats:
            return self.number(formats[kind], digest)
        if kind == 8:
            return self.string(digest, capture)
        if kind == 9:
            subtype = self.number("I", digest)
            count = self.number("Q", digest)
            if subtype == 9 or count > 4_000_000:
                raise ValueError("array_limit")
            for _ in range(count):
                self.value(subtype, digest)
            return None
        raise ValueError("unsupported_metadata_type")


def _gguf_metadata(stream):
    reader = _Header(stream)
    if reader.read(4) != b"GGUF":
        raise ValueError("not_gguf")
    version = reader.number("I")
    if version not in (2, 3):
        raise ValueError("unsupported_gguf_version_or_endianness")
    tensor_count, count = reader.number("Q"), reader.number("Q")
    if count > 100_000:
        raise ValueError("metadata_limit")
    wanted = {"general.architecture", "general.version", "general.file_type", "general.quantization_version"}
    values, tokenizer_hashes, template_hashes, seen = {}, {}, {}, set()
    for _ in range(count):
        key = reader.string()
        if key in seen:
            raise ValueError("duplicate_metadata_key")
        seen.add(key)
        kind = reader.number("I")
        is_template = key == "tokenizer.chat_template" or key.startswith("tokenizer.chat_template.")
        is_tokenizer = key.startswith("tokenizer.") and not is_template
        digest = hashlib.sha256() if is_tokenizer or is_template else None
        if digest is not None:
            digest.update(struct.pack("<I", kind))
        value = reader.value(kind, digest, capture=key in wanted or key == "tokenizer.chat_template")
        if key in wanted:
            values[key] = value
        if is_template:
            template_hashes[key] = digest.hexdigest()
        if is_tokenizer:
            tokenizer_hashes[key] = digest.hexdigest()
        if key == "tokenizer.chat_template" and kind == 8:
            values[key] = hashlib.sha256(value.encode("utf-8")).hexdigest()
    file_type = values.get("general.file_type")
    quant = _FILE_TYPES.get(file_type) if type(file_type) is int else None
    result = {
        "gguf_version": version, "tensor_count": tensor_count,
        "architecture": _label(values.get("general.architecture")),
        "version": _label(values.get("general.version")),
        "file_type": file_type if type(file_type) is int else None,
        "quantization": quant,
        "quantization_version": values.get("general.quantization_version") if type(values.get("general.quantization_version")) is int else None,
        "tokenizer_sha256": hashlib.sha256(_json_bytes(tokenizer_hashes)).hexdigest() if tokenizer_hashes else None,
        "chat_template_sha256": values.get("tokenizer.chat_template"),
        "chat_templates_sha256": hashlib.sha256(_json_bytes(template_hashes)).hexdigest() if template_hashes else None,
    }
    result["unverified_fields"] = {key: "absent_or_unsupported_in_artifact" for key, value in result.items() if value is None}
    return result


def _dataset_summary(stream):
    raw = stream.read(_MAX_MANIFEST + 1)
    if len(raw) > _MAX_MANIFEST:
        raise ValueError("manifest_limit")

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate_manifest_key")
            result[key] = value
        return result

    value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite_manifest")))
    if not isinstance(value, dict):
        raise ValueError("manifest_not_object")

    def project(item):
        if not isinstance(item, dict):
            raise ValueError("invalid_dataset_entry")
        safe = {}
        for key in ("version", "dataset_version", "data_version", "name", "status"):
            if key in item:
                entry = item[key]
                if entry is None or type(entry) is int and 0 <= entry <= 2**63 - 1 or _label(entry):
                    safe[key] = entry
                else:
                    raise ValueError("unsafe_manifest_label")
        if "records" in item:
            if type(item["records"]) is not int or not 0 <= item["records"] <= 2**63 - 1:
                raise ValueError("invalid_record_count")
            safe["records"] = item["records"]
        if "splits" in item:
            splits = item["splits"]
            if not isinstance(splits, dict) or len(splits) > 32:
                raise ValueError("invalid_splits")
            safe["splits"] = {}
            for key, count in splits.items():
                if key not in ("train", "training", "validation", "valid", "val", "test", "eval", "evaluation", "holdout"):
                    raise ValueError("invalid_split_name")
                if type(count) is not int or not 0 <= count <= 2**63 - 1:
                    raise ValueError("invalid_split_count")
                safe["splits"][key] = count
        if safe and "version" not in safe:
            safe.update(version=None, version_reason="not_declared_in_manifest")
        return safe

    summary = project(value)
    if "datasets" in value:
        datasets = value["datasets"]
        if not isinstance(datasets, dict) or len(datasets) > 256:
            raise ValueError("invalid_datasets")
        summary["datasets"] = {}
        for key, item in datasets.items():
            if not _label(key):
                raise ValueError("unsafe_dataset_label")
            summary["datasets"][key] = project(item)
    if not summary:
        raise ValueError("no_supported_manifest_fields")
    if "version" not in summary:
        summary.update(version=None, version_reason="not_declared_in_manifest")
    return summary


def _artifact(path, kind):
    result = {"artifact_id": None, "sha256": None, "size_bytes": None,
              "reason": None, "metadata" if kind == "model" else "summary": None}
    if kind == "model":
        result["metadata_reason"] = "artifact_not_verified"
    if not path:
        result["reason"] = "path_not_configured"
        return result
    try:
        target = Path(path).resolve(strict=True)
        # The lock covers verification + hashing + parsing: simultaneous callers
        # cannot each start a multi-GB hash on a cold cache.
        with _LOCK:
            for _ in range(2):
                before = target.stat()
                if not stat.S_ISREG(before.st_mode):
                    raise ValueError("not_regular_file")
                with target.open("rb") as stream:
                    if _stat_key(os.fstat(stream.fileno())) != _stat_key(before):
                        continue
                    handle_before = _handle_key(stream)
                    key = (str(target), kind, handle_before)
                    if key in _CACHE:
                        if _stat_key(target.stat()) == _stat_key(before) and _handle_key(stream) == handle_before:
                            _CACHE.move_to_end(key)
                            return copy.deepcopy(_CACHE[key])
                        continue
                    digest = _hash_stream(stream)
                    stream.seek(0)
                    parsed, reason = None, None
                    try:
                        parsed = (_gguf_metadata(stream) if kind == "model" else
                                  _dataset_summary(stream) if kind == "dataset" else None)
                    except (ValueError, UnicodeError, struct.error, RecursionError):
                        reason = "invalid_or_unsupported_gguf" if kind == "model" else "invalid_or_unsafe_manifest"
                    after = os.fstat(stream.fileno())
                    handle_after = _handle_key(stream)
                if handle_before != handle_after or _stat_key(before) != _stat_key(after) or _stat_key(after) != _stat_key(target.stat()):
                    continue
                result.update(artifact_id="sha256:" + digest, sha256=digest, size_bytes=after.st_size)
                if kind == "model":
                    result.update(metadata=parsed, metadata_reason=reason)
                elif kind == "dataset":
                    result.update(summary=parsed, reason=reason)
                else:
                    result.pop("summary", None)
                _CACHE[key] = copy.deepcopy(result)
                while len(_CACHE) > _MAX_CACHE:
                    _CACHE.popitem(last=False)
                return result
        result["reason"] = "artifact_changed_during_read"
    except (OSError, ValueError, TypeError):
        result["reason"] = "artifact_unavailable_or_invalid_path"
    return result


def _environment():
    versions = {}
    for name in ("fastapi", "httpx", "uvicorn", "llama-cpp-python", "torch", "transformers", "psutil"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return {"python": platform.python_version(), "python_implementation": platform.python_implementation(),
            "platform": platform.system(), "platform_release": platform.release(),
            "machine": platform.machine(), "logical_cpu_count": os.cpu_count(),
            "gpu": None, "gpu_reason": "not_probed", "tool_versions": versions,
            "tool_versions_reason": "null_means_distribution_not_installed_in_backend_python",
            "scope": "backend_process_not_inference_server"}


def _local_process_binding(model_path, model):
    """Verify trusted PID, model argument and loopback listener; no network IO."""
    result = {"verified": False, "pid": None, "create_time": None,
              "endpoint_port": None, "server_executable": None,
              "reason": "server_pid_not_configured"}
    configured_pid = os.getenv("FORGE_MODEL_SERVER_PID")
    if not configured_pid:
        return result
    if not configured_pid.isascii() or not configured_pid.isdigit() or not 0 < int(configured_pid) <= 2**32 - 1:
        result["reason"] = "invalid_server_pid"
        return result
    if not model["sha256"]:
        result["reason"] = "local_model_artifact_not_verified"
        return result
    try:
        endpoint = urlsplit(os.getenv("LLAMA_SERVER_URL", "http://127.0.0.1:8080"))
        host = endpoint.hostname
        port = endpoint.port or (443 if endpoint.scheme == "https" else 80)
        if endpoint.scheme not in ("http", "https") or endpoint.username is not None or endpoint.password is not None:
            raise ValueError("invalid_endpoint")
        address = None if host == "localhost" else ipaddress.ip_address(host)
        if address is not None and not address.is_loopback:
            raise ValueError("not_loopback")
    except (TypeError, ValueError):
        result["reason"] = "configured_endpoint_not_valid_loopback_url"
        return result
    try:
        import psutil
    except ImportError:
        result["reason"] = "psutil_not_installed"
        return result
    try:
        pid = int(configured_pid)
        process = psutil.Process(pid)
        created = process.create_time()
        argv = process.cmdline()
        arguments = []
        for index, arg in enumerate(argv):
            if arg in ("-m", "--model"):
                if index + 1 >= len(argv):
                    raise ValueError("missing_model_arg")
                arguments.append(argv[index + 1])
            elif arg.startswith("--model="):
                arguments.append(arg.partition("=")[2])
        if len(arguments) != 1 or not arguments[0]:
            result["reason"] = "missing_or_ambiguous_process_model_argument"
            return result
        process_path = Path(arguments[0])
        if not process_path.is_absolute():
            process_path = Path(process.cwd()) / process_path
        configured_path = Path(model_path).resolve(strict=True)
        if process_path.resolve(strict=True) != configured_path:
            result["reason"] = "process_model_argument_does_not_match"
            return result

        def listens():
            for connection in process.net_connections(kind="tcp"):
                if connection.status != psutil.CONN_LISTEN or not connection.laddr or connection.laddr.port != port:
                    continue
                bound = ipaddress.ip_address(connection.laddr.ip)
                if address is None and (bound.is_loopback or bound.is_unspecified):
                    return True
                if address is not None and (bound == address or bound.is_unspecified and bound.version == address.version):
                    return True
            return False

        if not listens():
            result["reason"] = "process_not_listening_on_configured_endpoint"
            return result
        try:
            executable = _artifact(process.exe(), "executable")
        except (psutil.Error, OSError):
            executable = {"artifact_id": None, "sha256": None, "size_bytes": None,
                          "reason": "server_executable_unavailable_or_access_denied"}
        executable.update(version=None, version_reason="not_probed_without_executing_server")
        # Revalidate artifact, listener and process identity after executable IO.
        fresh_model = _artifact(configured_path, "model")
        fresh_process = psutil.Process(pid)
        if (fresh_model["sha256"] != model["sha256"] or
                fresh_process.create_time() != created or not process.is_running() or
                process.cmdline() != argv or not listens()):
            result["reason"] = "process_or_artifact_changed_during_verification"
            return result
        result.update(verified=True, pid=pid, create_time=created, endpoint_port=port,
                      server_executable=executable,
                      reason="localprocesslistensconfiguredendpoint_andmodelargmatchesverifiedartifact")
    except (psutil.Error, OSError, ValueError, TypeError, OverflowError):
        result["reason"] = "local_process_unavailable_or_access_denied"
    return result


def build_experiment_manifest(*, model_path=None, dataset_path=None, prompt=None,
                              inference_settings=None, server_props=None):
    """Return JSON-safe local provenance. prompt must be the actual system prompt.

    No prompt contents, task text, raw metadata, source paths, URLs or server
    model names are retained. Only a verified trusted local PID/model/listener
    binding establishes a matched connection; no remote attestation is claimed.
    """
    trusted_model_path = model_path if model_path is not None else os.getenv("FORGE_MODEL_PATH")
    model = _artifact(trusted_model_path, "model")
    dataset = _artifact(dataset_path if dataset_path is not None else os.getenv("FORGE_DATASET_MANIFEST"), "dataset")
    props = server_props if isinstance(server_props, dict) else {}
    claimed_hash = props.get("model_sha256")
    claimed_hash = claimed_hash.lower() if isinstance(claimed_hash, str) and _SHA256.fullmatch(claimed_hash) else None
    local_process = _local_process_binding(trusted_model_path, model)
    runtime_values = _settings(props)
    runtime = {"values": runtime_values, "generation_settings": _settings(props.get("default_generation_settings")),
               "reported_model_sha256": claimed_hash,
               "reported_digest_matches_local_artifact": bool(claimed_hash and model["sha256"] == claimed_hash),
               "connection_status": "matched_local_process" if local_process["verified"] else "unverified",
               "reason": local_process["reason"], "local_process": local_process,
               "evidence_scope": "local_process_inspection_and_caller_supplied_props_not_remote_attestation"}
    prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest() if isinstance(prompt, str) else None
    safe_settings = _settings(inference_settings)
    report = {
        "schema_version": 1, "model": model, "dataset": dataset,
        "prompt": {"sha256": prompt_hash, "reason": None if prompt_hash else "system_prompt_not_provided", "scope": "system_prompt_only"},
        "inference_settings": {"values": safe_settings, "reason": None if safe_settings else "no_supported_settings_provided",
                               "omission_policy": "only_finite_allowlisted_numeric_and_boolean_settings"},
        "runtime": runtime, "environment": _environment(),
    }
    report["manifest_id"] = "sha256:" + hashlib.sha256(_json_bytes(report)).hexdigest()
    return report
