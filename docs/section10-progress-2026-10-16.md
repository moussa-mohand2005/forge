# Section 10 — implementation and evidence ledger

Goal: all six checklist section-10 requirements, not only a dashboard or budget sheet.

1. Measure TTFT, prompt/prefill, generation, routing/tools and full request time including continuation rounds.
2. Monitor process/system CPU/RAM and GPU/VRAM peaks for inference and training. Label measurement tools, sampling limits and unavailable devices.
3. Define cost per task with explicit local/cloud assumptions, missing inputs and currency. Never invent tariffs or silently replace missing costs by zero.
4. Measure energy if supported; otherwise report unavailable and why.
5. Correlate request/agent/tool/approval/success/failure/version trajectories without raw prompts, source text, secrets or cell values.
6. Bind experiment reports to actual artifact/dataset/prompt/tokenizer/quantization/runtime/hardware evidence rather than default labels.

Production implementation first, focused behavior/security checks and one integrated review. Existing no-Git checkout retained; no publishing, model downloads, or remote training control.

Interfaces: resource_metrics.ResourceMonitor(pid=None, torch_module=None).start()/stop() => JSON-safe dict; resource_metrics.compute_task_cost(duration_seconds, usage=None, energy_kwh=None, config=None) => JSON-safe dict. experiment_manifest.build_experiment_manifest(*, model_path=None, dataset_path=None, prompt=None, inference_settings=None, server_props=None) => JSON-safe dict. Missing verification remains explicit unavailable with reason, never guessed defaults.

Financial Budget skill explicitly requested: retain reference unchanged, create a separate financial artifact only using measured/task-supplied data; missing rates/budgets stay unavailable. It supplements, not replaces, implementation.

## Completion audit

- [x] Actual inference stream and three-round continuation measured; routing, tools, agent and root-request spans separate. Model-content TTFT and redacted API-emission TTFT explicitly different; server-only prefill/decode.
- [x] Live CPU/RAM sampling and recorded GPU/VRAM evidence from existing completed two-T4 training; training helper embedded into the regenerated local notebook. Historic missing CPU/RAM/energy explicitly unavailable.
- [x] Local/cloud/token cost formulas and explicit currency/rates; missing inputs and partial energy yield no complete total. No assumed electricity tariff.
- [x] GPU energy integration with per-device coverage and missing intervals/devices; no extrapolated whole-host energy. This local machine reports unavailable sensors.
- [x] Root/task/agent/tool/approval/failure correlation, bounded readers, payload-free records; SDK child inherits parent identity. GET stays read-only.
- [x] Real artifact/dataset/prompt/tokenizer/quantization/settings/process/listener binding, safe missing-field reasons, no invented versions.

Primary report: `docs/section10-llmops-2026-10-16.md`. Live ASGI request evidence: `docs/section10-http-runtime-2026-10-16.json`. Other live inference and existing Kaggle archive evidence linked in the report. No new Qwen training or remote session changes.

One read-only independent review, then one Important fixpass: monitoring/reporting failures cannot fail successful inference/training; continuation failures retain known usage/version links; partial GPU energy cannot appear as a complete cost. All demonstrated with regression tests. Accounting now survives inference-log write failure. Additional GET-readiness read-only regression fixed. No second reviewer.

Minor deferred findings: per-round requested vs effective max_tokens presentation, and clearer display of inference/root cost overlap (current root cost is not a sum of nested costs). Not a comprehensive security audit or model-quality benchmark.

Final full backend run: **747 passed, 6 skipped, 2 failed**, 94.23 s. Both failing tests predate this work:

1. `test_debugging_notebook.py::test_relaunch_selects_saved_step_and_passes_allocator_to_fresh_workers`: existing relaunch does not refresh resume to the newly saved checkpoint.
2. `test_frozen_baseline_runner.py::test_connection_refusal_records_transport_error`: Windows refusal classified as timeout rather than transport_error.

Do not describe the complete suite as green. Focused post-fix checks are recorded separately. Frontend **66 passed**, production build passed (existing >500 kB chunk warning).

Final post-fix focused verification (observability, resources, training-report safety, telemetry, read-only readiness): **110 passed, 4 skipped**, 8.57 s. Includes latest task-accounting/log-failure and partial-energy caller regressions added after the full-suite collection.

Financial Budget supplement: original template SHA unchanged; final workbook re-imported, inspected, recalculated/rendered and original formulas/panes/validation/CF/chart retained. Exporter limitation required OOXML native-part preservation with lxml namespace retention. `outputs/section10-20261016/ooxml-preservation.json` verifies all four retained tabs; final saved-file previews inspected. Example corporate figures remain labelled not Forge actuals; Forge cost sheet stays unavailable where actual prices/energy are missing.

Tariff web research is reference-only, with the ONEE VAT/date caveat; `selected_rate=null`. No user answer needed to finish instrumentation. The task-owned temporary llama-server PID 21560 was stopped after live probes; the user's remote Kaggle training was untouched.
