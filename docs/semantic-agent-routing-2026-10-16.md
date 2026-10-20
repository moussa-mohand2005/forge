# Semantic agent selection

## Change

`POST /api/workflows/agent` now asks the configured local model to select one of the six existing agent IDs. The LangGraph selector is asynchronous; manual `agent_id` continues to bypass routing inference. Existing response fields and `select_agent` / `run_agent` steps are unchanged. Kaggle training, datasets, model weights and file-write permissions were not modified.

The router receives only the original task as a JSON string field, with registry descriptions in a system message. Code, diff, context and file contents are not sent to the selector; they continue to the selected specialist unchanged. The model is instructed to interpret Darija, Arabic, French, English, negation and misspellings. This is a prompt capability request, not measured multilingual accuracy.

## Limits and safety

- One generation call, temperature 0, maximum 32 output tokens; no continuation, repair loop, keyword fallback or local default decision.
- Server tokenizer/template budget checks run before generation. One 20-second total routing deadline also includes these checks; this is an upper bound, not a measured latency improvement.
- Only a complete JSON object with the validated `agent_id` field is accepted. Invalid/unknown IDs, extra fields, empty responses, truncation, model errors and timeouts stop before the specialist call. Manual retry remains available; a disconnected model must be started for either inference path.
- Selecting an agent does not create files, run tools or authorize deployment. This endpoint retains its existing specialist text-generation contract; workspace file actions remain a separate path.
- `agent_routing` telemetry records model, selected ID, usage, latency and outcome, not raw task, code or response. Specialist result usage remains unchanged; routing usage is recorded separately.

## Verification

Contract tests exercise the real HTTP budget/response parsing and LangGraph/FastAPI path with an `httpx.MockTransport` upstream. They cover 24 four-language request examples, ambiguous keyword cases, explicit override, source isolation, invalid/truncated decisions, network failures, slow budget endpoints, safe HTTP errors and telemetry privacy. These tests prove model-decision plumbing, not whether a real model selects the correct specialist for those requests.

Initial regression run against the keyword selector: 38 failed, 2 passed. After implementation: 40 passed. Added deadline/HTTP/telemetry coverage: 45 passed. Independent review found upstream model metadata could carry arbitrary text into telemetry; a regression reproduced that leak, then the router was fixed to record only the configured identifier: **46 focused tests passed**.

Independent reviewer Mendel found no Critical issue; the one Important privacy issue above was fixed. Deferred minor test extensions: verify forwarding of file_path/language explicitly, and add a route-specific long-task budget rejection test (shared budget behavior already has separate coverage). These are test gaps, not claimed real-model validations.

Fresh full backend run after the privacy fix: **617 passed, 5 skipped, 2 failed** in 83.26 seconds. Both failures were previously observed outside routing: `test_debugging_notebook.py::test_relaunch_selects_saved_step_and_passes_allocator_to_fresh_workers` (older notebook launch does not reselect a saved checkpoint) and `test_frozen_baseline_runner.py::test_connection_refusal_records_transport_error` (Windows localhost refusal classified as timeout). The overall suite is not green; neither failure was hidden or repaired in this routing task.

Local model health probe `http://127.0.0.1:8080/health` was unavailable. No model was started, downloaded or trained by this task. Real multilingual selection accuracy, misrouting rate, cold/warm routing latency and injection resistance remain pending. Do not mark those checklist tasks complete based on mocked contract tests.

## Live check when the local model is running

Restart the backend so it loads the new selector, then use automatic agent selection in Forge. Example tasks:

- `هاد الفونكسيون كتطيح، عرف ليا السبب بلا ما تزيد تيستات` → expected Debugging.
- `حدد سبب تعطل البرنامج دون إنشاء اختبارات` → expected Debugging.
- `Explique pourquoi ce test échoue, sans écrire de tests` → expected Debugging.
- `Review this Dockerfile change; do not deploy anything` → expected Code Review.

Capture actual selected IDs and routing telemetry before reporting any accuracy. Explicitly choosing an agent should bypass the routing call. Model failure should display a safe error, not silently execute another agent.
