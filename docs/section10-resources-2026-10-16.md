# Section 10: resource, energy and cost measurements

Implemented only in `backend/app/resource_metrics.py`,
`backend/tests/test_resource_metrics.py`, this document, and
`training/resource_probe.py`. Shared application integration is left to its owner.

## Backend integration

```python
from app.resource_metrics import ResourceMonitor, compute_task_cost

monitor = ResourceMonitor(pid=model_server_pid)  # omit pid for own process only
monitor.start()
try:
    result = run_actual_task()
finally:
    resources = monitor.stop()

cost = compute_task_cost(
    resources["duration_seconds"],
    usage={"input_tokens": actual_input_tokens, "output_tokens": actual_output_tokens},
    energy_kwh=resources["energy"]["kwh"],
)
```

Persist the returned resources/cost with the task result, including failure paths.
Both lifecycle methods return JSON-safe dictionaries. `start()` returns an
acknowledgement; `stop()` returns the report and is idempotent. Instances are
one-shot and lifecycle calls should come from one controlling thread. The explicit
PID must come from trusted server configuration, never an unrestricted public API
parameter. The module creates no routes and accepts no executable commands.

`psutil` is installed in this workstation's Python but absent from
`backend/requirements.txt` at inspection. The dependency owner should add
`psutil>=5.9,<8` for deployed CPU/RAM support. Missing psutil degrades to explicit
limitations rather than fabricated values. No NVML binding is required: the GPU
backend uses an installed NVIDIA driver `nvidia-smi` executable. Torch remains
optional and is never imported by the resource module.

## Report schema (version 1)

| Field | Meaning |
| --- | --- |
| `duration_seconds`, `sample_count` | Monotonic monitor interval, number of sampling attempts |
| `processes[]` | Own process plus optional server and recursively discovered children; PID/create time identity, last RSS/CPU%, observed peak RSS/CPU% |
| `system` | Last interval CPU%, used/available/total RAM bytes, observed peak used RAM |
| `gpu.available/source/devices[]` | NVIDIA query success; UUID, name, last device used/total VRAM bytes and watts, observed device VRAM/watts peaks |
| `gpu.devices[].process_vram` | Last compute-process VRAM readings for selected PIDs; null if query failed, empty if none reported |
| `gpu.devices[].energy_joules/power_coverage_seconds` | Trapezoidal integral and summed valid measured intervals, per physical device |
| `torch.available/devices[]` | Each visible CUDA device's peak allocated/reserved bytes in this Python process |
| `energy.available/kwh/coverage[]/scope/reason` | Sum of measured GPU integrals; each device's covered seconds and fraction of monitor duration |
| `limitations[]` | Deduplicated sensor/access/unsupported hardware reasons |

Unavailable numeric measurements are null or absent, never invented zero. True
observed zero is retained. Process CPU% uses psutil's convention (100% per logical
core, so a multithreaded process can exceed 100%). System CPU% is normalized over
all CPUs. The initial process CPU reading is null until an interval exists.
Process records retain their last successful reading after exit, not a claim that
they remain alive; disappeared child processes can fall between samples.

## Costs

Configure a server-side JSON object in `FORGE_COST_CONFIG`, or pass `config=`.
An explicit `{}` overrides the environment. No tariff or currency is assumed.
Example below is a **synthetic pricing fixture**, not a local electricity quote:

```json
{
  "currency": "MAD",
  "electricity_per_kwh": 2,
  "amortization_per_hour": 3,
  "cloud_per_hour": 4,
  "input_per_million_tokens": 5,
  "output_per_million_tokens": 6
}
```

Electricity = kWh × tariff; hourly terms = seconds / 3600 × rate; token terms =
actual tokens / 1,000,000 × rate. All supplied terms are additive; configure only
terms applicable to the deployment to avoid counting overlapping cloud/hardware
charges. Unknown config keys, invalid JSON, booleans, strings, negative/nonfinite
numbers and arithmetic overflow raise `ValueError`. Currency must be an uppercase
three-letter ASCII code; no exchange conversion or ISO membership lookup occurs.
Usage may contain additional provider metadata; only `input_tokens` and
`output_tokens` are priced. Null token counts mean missing, while zero is known.

Returns `available`, `currency`, `components`, `subtotal`, `total`,
`missing_inputs`, and `scope`. `available` means all configured terms can be
priced and currency is supplied. Unconfigured terms are excluded. Missing
quantities yield null components and total, with a partial subtotal. No configured
rates yields a missing `pricing_rates` entry and null total. A supplied zero rate
does not remove the requirement to know its quantity. Supplying GPU-only energy
prices that measured subset; it never becomes whole-machine or task-attributed
energy through cost calculation. Currency-less subtotals have no monetary unit.

## Training integration

```python
from training.resource_probe import measure_training

with measure_training("run-resources.json", torch_module=torch) as measurement:
    trainer.train()  # actual trainer, actual callbacks/data owned by caller
    measurement.usage = actual_token_usage_if_known
```

For an existing trainer callback, create one helper at training begin and call
`start()`, then `finish(error=exception)` from its end/error hooks or a `finally`
block. No trainer package dependency is required. Reports include label, status,
error type (not exception text or training data), resources, and cost. Context
exit writes UTF-8 JSON even on a training exception and propagates that exception.
An invalid cost configuration is recorded as unavailable without discarding
resources. Default output is stdout; explicit paths must have an existing parent
and overwrite that file. Write failures propagate on normal completion; during
training failure the original exception is preserved and stderr notes the failure.
Hard termination, interpreter crashes, and unwritable storage cannot guarantee a
report. Supply a Torch module only for training in the current Python process.

The only CLI workload is explicitly diagnostic:

```powershell
python training/resource_probe.py --cpu-diagnostic
# Optional: --output existing-directory/report.json
```

It runs 20 CPU SGD steps on a tiny Linear(8,1) with synthetic ones; it does not
load user weights or datasets, run arbitrary commands, or simulate GPU training.
Torch is imported only inside this CLI workload; an import failure is also
reported by the surrounding context. This is not representative model training.

## Hard limits and verification

Sampling uses one daemon thread, an interruptible 0.5-second wait, and at most two
fixed, shell-free nvidia-smi queries per cycle, each with a 1-second subprocess
timeout. Failed GPU queries clear the interpolation chain. Valid power samples
are integrated only across gaps <=3 seconds, with no extrapolation before the
first or after the last reading. No CPU/RAM/disk/network/PSU power model exists.
Energy covers whole GPU devices, including unrelated workloads, and is not
attributable to the selected PID. Coverage is reported separately per device;
missing devices or intervals are not filled. NVIDIA compute-process queries may
omit graphics contexts or return N/A under WDDM; empty process lists do not mean
zero VRAM. AMD/Apple GPUs are unsupported by this backend.

`stop()` joins the sampler then takes a final sample, so GPU query timeouts can
add roughly four seconds in the worst case (in-flight plus final cycle), plus
host scheduling/process-enumeration overhead. psutil/OS calls have no hard wall
timeout. Measurements include monitor overhead. Peaks are sampled lower bounds,
not OS lifetime maxima. Torch peaks are read without resetting global allocator
state; they may predate start or include concurrent work. Call
`torch.cuda.reset_peak_memory_stats(device)` yourself on each device before an
isolated measurement if interval-local peaks are needed. No CUDA synchronization
is forced; the trainer owns completion of asynchronous work. Multiple overlapping
task monitors do not isolate shared host or GPU usage. Reports aggregate readings
without retaining full sample histories; process history grows with distinct
observed process identities.

Focused verification: six tests cover real host sampling/thread shutdown,
synthetic arithmetic and strict validation, GPU energy gaps, all-device Torch
peaks, bounded GPU command timeout failure, and training exception reports.
The four initial tests failed on missing modules before implementation, then
passed. Real CPU diagnostic on this workstation completed 20 optimizer steps,
13 monitor samples over approximately 6.1 seconds and 278,122,496-byte observed
peak RSS (includes Torch import). NVIDIA executable and Torch CUDA were absent,
so GPU energy remained null. These values are diagnostic evidence, not production
training benchmark results. Run: `python -m pytest backend/tests/test_resource_metrics.py -q`.

The workspace-wide `python -m pytest -q` attempt stopped with 35 collection errors;
it is not a passing full-suite verification. Missing `mcp` blocked these backend
test modules: `test_agent_workflow`, `test_agents`, `test_api_errors`,
`test_auto_continuation`, `test_benchmark_compare`, `test_chat`, `test_chat_stream`,
`test_connector_context`, `test_context_api`, `test_deploy_plan`,
`test_docker_sandbox`, `test_file_edits`, `test_generated_tests`, `test_git_ci`,
`test_mcp_client`, `test_model_output`, `test_model_status`, `test_observability`,
`test_project_e2e`, `test_project_manifest`, `test_project_report`, `test_quality`,
`test_request_logging`, `test_sandbox_api`, `test_security_audit`,
`test_security_controls`, `test_telemetry`, `test_token_budget`,
`test_training_readiness`, `test_workflows_tools`, and `test_workspace_actions`.
Missing `eval` blocked vendored
`datasets/agents/devops/raw/nl2bash/eval/zss/tests/` modules `test_api`,
`test_compare`, `test_metricspace`, and `test_regress`. No shared dependencies or
these out-of-scope tests were changed.
