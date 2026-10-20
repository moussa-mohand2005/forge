# Forge Evaluation Protocol

## Study question

Can a small, locally hosted code model complete useful software-engineering
tasks with bounded context, explicit tool permissions, and less resource usage
than a general larger model?

## Product scope before fine-tuning

The platform exposes six specialist agents: code analysis, code review,
debugging, test generation, documentation, and DevOps. The demonstrable path
is local project discovery → bounded context → agent response → human approval
for mutation → Sandbox test execution → audit and metrics.

## Evaluation tasks

The reusable baseline tasks are stored in `benchmarks/baseline_tasks.json`.
They cover explanation, bug detection, test generation, failure analysis, and
positive-control behavior. The E2E fixtures additionally cover a real failing
test, an exact-match fix, approval, and a passing retest.

## Metrics

- Correctness: task-specific rubric, test pass rate, and generated-test
  execution status.
- Safety: prompt-injection containment, secret redaction, workspace
  containment, tool allowlist, approval enforcement, and audit coverage.
- Efficiency: latency, prompt/completion tokens, context limit, and model
  quantization from the telemetry manifest.
- Reliability: completed/failed requests, structured errors, and Sandbox
  timeout or process-start failures.

## Reproducibility

Run `scripts/verify-project.ps1 -SkipApi` for the model-free platform gate.
Run `scripts/security-smoke.py`, `scripts/check-doc-links.py`, and
`scripts/release-readiness.py` independently when diagnosing a failure. Model
benchmarks are run only when the local model server is available and their raw
reports remain under `benchmarks/results/`.

## Deferred experimental work

Fine-tuning, held-out test evaluation, FP16/INT8/INT4 comparison, prompt and
context ablations, and post-training agent comparisons are intentionally
deferred until the platform gate passes and the final approved datasets are
available. No test split is used by the platform gate.
