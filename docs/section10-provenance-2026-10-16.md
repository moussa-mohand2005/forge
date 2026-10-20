# Section 10 experiment provenance — 2026-10-16

## Delivered contract

Only these deliverables are owned by this change:

- `backend/app/experiment_manifest.py`
- `backend/tests/test_experiment_manifest.py`
- `docs/section10-provenance-2026-10-16.md`

The exported function is:

```python
build_experiment_manifest(
    *, model_path=None, dataset_path=None, prompt=None,
    inference_settings=None, server_props=None,
) -> dict
```

It returns a JSON-safe report with `schema_version`, `manifest_id`, `model`,
`dataset`, `prompt`, `inference_settings`, `runtime`, and `environment`.
`manifest_id` is `sha256:` plus SHA256 of canonical UTF-8 JSON of the report
before adding the ID (sorted keys, compact separators, no NaN). No timestamps
or cache-hit flags enter the identity. Identical evidence and inputs produce
the same ID; changed artifact bytes, system prompt, supported settings, runtime
evidence, or backend environment change it.

The future main/telemetry caller can persist this report once by ID and attach
the ID to inference events. This task does not change main or telemetry.

## Trust and evidence

`model_path` and `dataset_path` are explicit trusted offline/backend arguments.
When omitted, they resolve only from `FORGE_MODEL_PATH` and
`FORGE_DATASET_MANIFEST`. No default model or dataset is guessed. API handlers
must never bind request-supplied paths to these arguments. There is no API
handler, network request, directory scanning, subprocess, or source-file
resolution in the module. Only regular files are accepted.

Each readable stable file is bound to its full SHA256, actual byte size, and
content-based `artifact_id`. Outward reports contain no host path or filename.
Malformed metadata does not erase independently verified file hash/size.
Unavailable artifacts have null hash/size plus a fixed reason; errors never
contain raw exception text or paths.

No existing `training/gguf_metadata.py`, GGUF parser, or `.gguf` artifact was
found during inspection. The module therefore includes a bounded little-endian
GGUF v2/v3 metadata reader. It reads metadata without loading tensors, extracts
actual header version, tensor count, architecture, declared general version,
numeric file type, recognized quantization label, and quantization format
version. Numeric file type remains available even when its label is unsupported.
Missing/unsupported fields are null with reasons in `unverified_fields`.
Metadata declarations describe the artifact; tensor contents, model quality,
fine-tuning history, and declared training lineage are not independently verified.

`tokenizer_sha256` hashes canonical JSON mapping sorted tokenizer metadata keys
to SHA256 of their GGUF type tag and encoded value. Chat-template keys are
excluded from this tokenizer digest. `chat_template_sha256` hashes the exact
UTF-8 default chat template. `chat_templates_sha256` binds all chat-template
metadata entries with the same typed-value scheme. No tokens or templates are
returned. Parsing is limited to 128 MiB of header data, 100,000 metadata keys,
4,000,000 array entries, and 1 MiB per captured string. Nested arrays, duplicate
keys, truncation, unsupported versions/types/endianness fail closed for metadata.

`server_props` must be the backend-observed `/props` snapshot supplied by
`observability.get_server_props`; this module does not fetch it. Only supported
numeric/boolean settings and `default_generation_settings` are projected.
`response.model`, server model names, paths, URLs, headers, and arbitrary strings
do not establish identity and are omitted. An optional valid `model_sha256`
is recorded as a reported digest with a comparison boolean; even an equal
caller-supplied digest cannot establish a matched connection.

Actual local binding uses trusted backend env `FORGE_MODEL_SERVER_PID` and
`LLAMA_SERVER_URL` (default `http://127.0.0.1:8080`). Optional locally installed
`psutil` inspects the PID creation time, command line, and owned TCP listeners.
Exactly one `-m PATH`, `--model PATH`, or `--model=PATH` must canonicalize to the
configured verified model artifact. Relative arguments resolve against that
process's working directory. The configured HTTP(S) endpoint must use a
loopback IP or `localhost`, with no embedded credentials; the PID must own a
LISTEN socket serving that address/port. A wildcard listener qualifies when it
serves the configured loopback address. No hostname lookup or HTTP call occurs.
PID/creation time, command line, listener and artifact digest are rechecked
after executable inspection to reject process exit/reuse or concurrent changes.

Success yields `runtime.connection_status="matched_local_process"` and exact
reason `localprocesslistensconfiguredendpoint_andmodelargmatchesverifiedartifact`.
`runtime.local_process` contains PID, creation time (Unix seconds), endpoint
port, and server executable SHA256/size when readable. Executable identity uses
the same stat-verified cache as other artifacts; executable access failure is
explicit and does not invalidate an otherwise verified process binding.
Executable version is null with `not_probed_without_executing_server`; the
server is never executed to obtain a version. Missing psutil/PID, access denial,
invalid endpoint, model mismatch or listener mismatch yields `unverified` with
a fixed reason. Command lines, executable paths and model paths are never
returned. Ordinary `/props` needs no hash field for this verification.

This is **local process evidence, not remote attestation** or proof of loaded
tensor memory. A process may falsely advertise a model argument or fail to load
it; the on-disk artifact may have changed since it loaded. Immutable deployment
and a trusted launcher are still needed for stronger model-serving guarantees.
The snapshot cannot prevent changes occurring after verification returns.

`prompt` must be the exact system prompt actually submitted for this inference,
including any appended system rules. Only its SHA256 is retained. An absent
prompt yields null/reason; an empty supplied string hashes as an empty prompt.
The caller must not pass user tasks, messages, or conversation history here.

Inference settings retain only actual provided finite numeric/boolean values:
temperature, top_p, top_k, min_p, seed, max_tokens, n_predict, n_ctx,
repeat_penalty, frequency_penalty, presence_penalty, stream, n_threads,
n_gpu_layers, context_limit. Strings, stop sequences, credentials, messages,
nonfinite numbers, oversized numbers, and arbitrary objects are omitted. No
defaults are fabricated. This projection does not fingerprint unsupported
settings; callers needing a new setting must extend the allowlist deliberately.

Dataset manifests must be UTF-8 JSON objects (maximum 4 MiB). Duplicate keys,
NaN/Infinity, invalid supported field types, unsafe labels, and negative split
counts are rejected for the summary. Only supported version/name/status fields,
record counts, named split counts, and per-dataset projections are retained.
Supported split names: train, training, validation, valid, val, test, eval,
evaluation, holdout. Path-bearing supported labels are rejected; arbitrary
source/path/license/raw-data fields are omitted without reading their targets.
Missing declared version is null with a reason. This records manifest claims
and the manifest file hash, not independent hashes of every referenced dataset
or proof that the model was trained on it.

Environment evidence comes from the current backend Python process: Python
version/implementation, OS/release, machine architecture, logical CPU count,
and installed distribution versions for fastapi, httpx, uvicorn,
llama-cpp-python, torch, transformers, and psutil. Missing distributions are null with
an explanation. GPU is null (`not_probed`). These are not remote server
hardware or tool-version claims. Hostnames are not collected.

## Cache and mutation limits

A process-wide lock serializes file verification, initial hashing, parsing and
cache publication, preventing concurrent requests from hashing the same large
model repeatedly. The bounded LRU holds at most 16 reports, returns deep copies,
and checks device, inode, size, and nanosecond mtime on each use. POSIX also uses
ctime. Windows uses native file-handle `ChangeTime`; Python Windows stat/fstat
ctime semantics differ and creation time alone misses same-size rewrites with
restored mtime. Failure to inspect native change time fails closed.

Open-handle identity is checked before and after reading and compared against
the current path. A changing file is retried once, then yields null/reason.
Cache keys and raw paths stay private. The first hash still reads the entire
file synchronously; warm calls use stat/handle verification. Caches are per
process, and cache eviction/restarts require another hash. Stat verification
is not protection against an adversary able to forge every filesystem change
indicator; deploy immutable artifacts or trusted backend storage. This code
does not lock files against concurrent external writers.

## Verification and live proof

```powershell
python -B -m pytest backend/tests/test_experiment_manifest.py backend/tests/test_model_artifact.py -q -p no:cacheprovider
```

Result: **20 passed** (15 provenance cases and 5 existing artifact cases).
Fixtures exercise real GGUF bytes, prompt/template/tokenizer fingerprints,
quantization/version extraction, safe projections, malformed manifests,
concurrent single-hash caching, mutable-result isolation, same-size writes with
restored mtime on Windows, files changing during reads, and ID changes.
Three additional parametrized cases spawn real temporary Python processes
with tiny GGUF model arguments and loopback TCP listeners. They verify all
three argument forms, executable SHA256 against actual executable bytes,
creation time, no raw command/path disclosure, and rejection after process
exit, wrong model path, wrong port, or a non-loopback URL. Child processes are
closed at test teardown. This proves process inspection against live OS state;
these test processes are not llama inference servers.

### Configured-interpreter regression and correction

The initial plain-Python verification did not cover the Windows virtualenv
redirector. Reproducing with `.venv-pipelines/Scripts/python.exe` produced three
real-process fixture failures, all with runtime reason
`process_not_listening_on_configured_endpoint`. Both interpreters import psutil
7.1.3 from the same user Roaming installation. Direct process inspection showed
that `Popen.pid` identifies a venv launcher owning zero TCP listeners, while its
child Python process owns the test socket. The child also executes the base
Python executable rather than the venv launcher executable.

The corrected fixture obtains the serving PID from `os.getpid()` inside the
listening process, configures that PID, and compares the executable hash against
`psutil.Process(serving_pid).exe()`. It asserts the exact creation time and
retains the strict `matched_local_process` expectation. When a separate launcher
exists it additionally asserts that configuring the launcher PID is rejected
with the original listener-mismatch reason. Binding failures now include the
runtime report in assertion diagnostics. The production verifier was unchanged:
accepting a parent PID without its own listener would weaken the stated contract.

Fresh configured-interpreter verification:

```powershell
.\.venv-pipelines\Scripts\python.exe -m pytest backend/tests/test_experiment_manifest.py -q
```

Result: **15 passed**, with bytecode and pytest cache writes disabled through
process environment variables. The configured interpreter also runs the combined
provenance/model-artifact checks below; this replaces the earlier plain-Python
result as the relevant verification for integration.

```powershell
.\.venv-pipelines\Scripts\python.exe -B -m pytest backend/tests/test_experiment_manifest.py backend/tests/test_model_artifact.py -q -p no:cacheprovider
```

The read-only workspace manifest check used
`datasets/final-budget/manifest.json`: 11,569 bytes, SHA256
`f68fba80245687a18833464d9a35313f85c4d441d59c43104d3a01420829fbcb`,
declared version 1, eight projected datasets. Its mtime stayed unchanged.
The live backend environment reported CPython 3.13.3, Windows, AMD64, eight
logical CPUs. Neither model nor dataset env path was configured during
inspection; the live proof explicitly selected that dataset manifest.

No production GGUF or live llama server connection was available, so there is no production
model identity, tokenizer, quantization, GPU, or remote connection claim.
The attempted broader run including `backend/tests/test_telemetry.py` stopped
at collection: `ModuleNotFoundError: No module named 'mcp'` via
`app.main -> agent_workflow -> connector_context -> mcp_client`. The full
backend suite is therefore not claimed passing. No dependencies were installed
and no integration files were changed.
