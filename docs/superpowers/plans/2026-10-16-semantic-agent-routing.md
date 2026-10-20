# Semantic agent routing — implementation plan

User approved direct implementation: replace keyword routing in the LangGraph agent workflow with the configured local model, without changing Kaggle training or file-write authority. Existing manual selection remains authoritative. Work inline (no Git repository); no extra approval rounds.

Design: one bounded model selection request using only the user's task, six registry IDs and a strict JSON decision. Reuse server-side token-budget checks and safe model errors; do not use automatic continuation or keyword/default fallback. Async selector precedes the existing specialist call. Route selection has no tool/file execution authority. Record routing latency/usage separately without raw content.

- [x] RED: HTTP-backed workflow tests for model-controlled choice, four languages, manual override, source isolation, malformed/truncated answers and transport failures (38 failed, 2 passed against old selector).
- [x] GREEN: implement selector and async graph node, preserving API response fields/steps (40 passed; expanded timeout/HTTP/privacy coverage 45 passed).
- [x] Full suite, independent read-only review and scoped fixes; document unavailable live local model and known unrelated failures. Final full run: 617 passed, 5 skipped, 2 existing unrelated failures; overall suite is NOT green.
- [x] Update checklist: implementation/contract tests complete, real semantic-quality/misrouting measurement remains pending.

Ruling: route on task only, not potentially huge/untrusted code/diff/context. This protects the selection boundary and latency; if a task is ambiguous the model may need manual selection, not automatic code-based inference. No keyword fallback is retained.
Ruling: preserve existing workflow API rather than add routing diagnostics fields; route cost/latency is separate telemetry. Caller-visible specialist usage is unchanged, so consumers must aggregate telemetry for total workflow cost.

Final review: Mendel (independent, read-only) found one Important issue: untrusted upstream model metadata could leak text to telemetry. Regression observed RED, fix pins metrics to configured model ID, focused suite GREEN (46 passed). Reviewer closed; no second review.
Final minor (deferred): explicit file_path/language forwarding/isolation coverage.
Final minor (deferred): route-specific long-task budget rejection coverage.
Final Ruling: real model language/negation/misspelling/injection accuracy remains unjudged because health at localhost:8080 was unavailable; no semantic success rate inferred from MockTransport.
Final Ruling: full-suite outcomes are verified by the main agent; known unrelated notebook-resume and Windows refusal-classification failures are documented, not fixed in routing scope.
Final Ruling: Kaggle/historical state outside the supplied files was not reviewed; this task never calls Kaggle or edits training files. No Git baseline exists, so no claim about unrelated local changes.

Final verification: python -m pytest backend/tests/test_agent_workflow.py -q --tb=short → 46 passed; python -m pytest backend/tests -q --tb=short → 617 passed, 5 skipped, 2 failed in 83.26 s. Failures: test_relaunch_selects_saved_step_and_passes_allocator_to_fresh_workers; test_connection_refusal_records_transport_error. Frontend automatic mode already omits agent_id and uses this endpoint; no frontend API migration needed.

Review focus: raw source must not steer routing; invalid model IDs must never run a specialist; explicit IDs bypass the model; one short bounded request cannot continue indefinitely; errors/telemetry must not leak task/source/model content.
