# Independent frozen baseline sidecar — 2026-10-13

`training/run_frozen_baseline.py` uses Python's standard library and is independent
of the application backend. It consumes all 80 frozen cases (10 per dataset), in
their existing order, without resampling or shortening any message. No model,
tokenizer, archive, training process, or reference scorer is loaded.

The exact byte bindings are:

| Input | SHA256 |
| --- | --- |
| `datasets/training-overlap-screened-20261013/manifest.json` | `aa924c323632bdd3265b62263515618c3c60678f9829a69d46771f86ecca4392` |
| `benchmarks/frozen-overlap-20261013/lock.json` | `df41363d3a87c34bf5d9b3dd17052ce85c52e1fea93f1b4bec83b54b43872f77` |
| `benchmarks/frozen-overlap-20261013/samples.jsonl` | `f6a0d81c5980438c0c1746d921e39982ec74b92d9fc79bcdb221b007e6d280eb` |

The runner checks all three pins, lock-to-manifest/sample bindings, selected IDs,
per-dataset denominators, Test split, pending eligibility, and the actual message
schema. It consumes the same in-memory byte snapshots it validated. Even a
coordinated edit of samples and their lock digest is rejected. Supporting a new
freeze requires an intentional code change to the bindings.

## Model-free preflight

From the workspace root, choose a new output directory:

```powershell
python -B training/run_frozen_baseline.py --output tmp/frozen-preflight-new
```

The default mode performs no HTTP requests. It stages `prepared.json` and
`summary.json` on the output filesystem and publishes the complete directory by
rename after validation. Existing files, directories, and dangling links at the
output path are refused. There is no overwrite or resume option. Atomic directory
publication relies on the target Windows rename semantics, which refuse an
existing destination. No outcome file is created in model-free preflight.

Without a model configuration, the preflight records message digests; request
digests are null because the model field has not yet been supplied. Passing a
configuration in preflight validates it and prepares exact request digests, still
without contacting its endpoint. A later HTTP run requires its own new output.

## Explicit local inference (operator action only)

Create a JSON configuration with actual values for the local deployment. The
following illustrates its schema; placeholder values must be replaced:

```json
{
  "endpoint": "http://127.0.0.1:8000/v1/chat/completions",
  "model_identity": {
    "model": "LOCAL_SERVER_MODEL_NAME",
    "revision": "EXPLICIT_LOCAL_ARTIFACT_REVISION"
  },
  "runtime_provenance": {
    "runtime": "ACTUAL_SERVING_RUNTIME",
    "version": "ACTUAL_VERSION",
    "device": "ACTUAL_DEVICE",
    "dtype": "ACTUAL_DTYPE",
    "quantization": "ACTUAL_QUANTIZATION_OR_NONE"
  },
  "timeout_seconds": 60,
  "generation": {"seed": 42, "temperature": 0, "max_tokens": 512}
}
```

`model_identity` must include a model name and either a 64-hex-digit
`artifact_sha256` or an explicit nonempty `revision` (both are allowed). Runtime,
version, device, dtype and quantization strings are required. These are recorded
user claims; the runner cannot attest which model bytes a server actually loaded.
The reported response model is preserved separately and never substituted for
the configured identity.

After the operator starts their server, the explicit invocation is:

```powershell
python -B training/run_frozen_baseline.py --mode http --config PATH_TO_CONFIG.json --output tmp/frozen-http-new
```

Only HTTP loopback IPs or `localhost` are accepted; `localhost` connects to
127.0.0.1. The URL must end in `/chat/completions`. Proxies, redirects, credentials
in the URL, query parameters, and external endpoints are unsupported. Authenticated
servers and HTTPS are not supported by this sidecar. No server is started by it.

Each request contains only the model selector, generation settings, `stream:false`,
and the exact frozen `inference_messages`: two objects with only `role` and
`content`, respectively system and user. Reference answers, source metadata, case
IDs, and model/runtime provenance are never sent. The full message content is
encoded as UTF-8 JSON without slicing, normalization or truncation.

Every case uses the same configured generation budget. Defaults are seed 42,
temperature 0 and max_tokens 512; the three settings are configurable through
`generation`. Unknown top-level or generation settings are rejected. There is
one request per case with no retry or automatic continuation. A server may ignore
seed, apply its own chat template, or truncate internally: the client does not
verify those behaviors. Equal max_tokens across tokenizers does not establish
equal effective token budgets or equivalent model bytes.

## Runtime evidence and interpretation

`prepared.json` remains the immutable prepared plan. `summary.json` is replaced
atomically after every recorded case and at termination. `events.jsonl` records
each request start before dispatch. `outcomes.jsonl` appends and fsyncs one final
record per case. Records include run/model identity, input and request digests,
generation settings, HTTP status/headers, raw response as exact base64 and decoded
text, parsed JSON where available, response model, usage, finish reason, cutoff
flag, latency, status and error. Base64 is authoritative for invalid UTF-8.

HTTP errors, socket timeouts, transport failures, incomplete HTTP bodies, and
malformed successful response schemas become case errors; subsequent cases still
run. A successful schema requires exactly one choice with string content and a
string or null finish reason. Usage is preserved as reported, and may be absent.
`length`/`max_tokens` mark a cutoff, known other finish reasons mark no reported
token cutoff, and null/unrecognized reasons leave truncation unknown. Raw evidence
and a reported finish reason survive malformed content. `input_truncated:false`
describes the client only. Timeouts are socket-operation timeouts, not a total
wall-clock deadline; latency is measured with a monotonic clock.

KeyboardInterrupt during request processing marks the current case cancelled;
an internal runner exception marks it failed. Both preserve prior records and
append explicit `not_attempted` outcomes for remaining cases. Abrupt process kill,
machine failure, interruption during persistence, or unavailable storage cannot
guarantee a final cancellation record or finalized summary. Previously fsynced
records and request-start events remain available for audit. A request-start
event without a final outcome is unresolved, not evidence of success. No automatic
recovery, replay or inference is performed. The directory is always refused on a
new invocation, including after interruption.

Summary denominators stay at all 80 selected cases, including errors,
cancellations, and unattempted cases. Operational success rate is successful HTTP
response parsing divided by 80; it is not model correctness. Counts, cutoffs and
latency are the only computed metrics. `semantic_ground_truth:false`, candidate
eligibility and CodeAnalysis `pending_review`, and `security_score:null` remain
explicit even after a completed inference run. No lexical matching or security
quality score is computed. `completed` means traversal finished, and may include
case errors. CLI exits 0 for preflight/error-free traversal, 1 for failed runs or
any case error, 130 for cancellation, and 2 for configuration/input errors.

## Scoped verification evidence

Tests were written before the runner. The first meaningful RED run had 22 failed
cases because the runner was missing. The first GREEN run passed those 22 cases.
Three subsequent RED regressions exposed finish-reason loss on malformed content,
unknown cutoff classification, and incomplete HTTP body acceptance; those were
then fixed. The targeted test file contains these contracts (including parameter
variants):

- `test_preflight_real_candidate_no_network`: actual frozen candidate and no HTTP.
- `test_rejects_tampering_before_publishing`: samples, lock and manifest mutation.
- `test_rejects_joint_lock_sample_rewrite`: coordinated replacement is rejected.
- `test_refuses_existing_output_without_modification`: preserves existing output.
- `test_invalid_inference_config_never_publishes`: identity, runtime, remote URL,
  invalid budget/timeout/mode rejection before output publication.
- `test_http_exact_messages_raw_evidence_and_shared_budget`: all 80 exact inputs,
  no reference leakage, exact wire digests, raw responses, identity and cutoffs.
- `test_errors_retained_no_retry_full_denominator`: HTTP 429/302 and malformed
  replies remain in the denominator with no retries or redirect following.
- `test_timeout_recorded_and_remaining_cases_continue`: real local HTTP timeout.
- `test_cancellation_preserves_flushed_progress_and_all_outcomes`: interruption
  after a durable success retains all 80 case outcomes.
- `test_runtime_failure_preserves_prior_success`: internal failure finalization.
- `test_custom_budget_revision_identity_and_unknown_cutoff`: configurable shared
  settings, revision-only identity, missing usage/finish evidence.
- `test_atomic_preflight_failure_does_not_publish`: staging failure is private.
- `test_connection_refusal_records_transport_error`: local connection failure.
- `test_finish_evidence_survives_malformed_content_and_unknown_reason`: cutoff
  evidence survives malformed content; unknown reasons remain unknown.
- `test_incomplete_http_body_cannot_be_success`: declared response body cut short.
- `test_cli_default_is_preflight_and_http_requires_config`: subprocess CLI gates.

Command (only the targeted file, no cache or bytecode writes):

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
python -m pytest backend/tests/test_frozen_baseline_runner.py -q -p no:cacheprovider --tb=short
```

All HTTP testing uses real loopback servers with synthetic responses or local
connection failures. No model inference, external calls, downloads, installs, or
training was performed. The full application suite is reserved for the main run.
Real serving-runtime compatibility, actual model identity, server determinism,
tokenizer equivalence, semantic quality, security quality, and forced power-loss
durability have not been established by these tests.
