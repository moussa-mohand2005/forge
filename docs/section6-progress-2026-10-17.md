# Section 6 execution ledger

Plan: `docs/superpowers/plans/2026-10-17-section6-tests-sandbox.md`.

User authorized finishing section 6, not a smaller Docker-only deliverable. Five checklist requirements remain the completion authority.

Initial evidence: Docker client 28.4.0 installed; Linux engine pipe absent. WSL default docker-desktop, version 2. Started installed Docker Desktop hidden, no OS settings changed. Existing generated-test API calls the host runner, direct helper lacks approval check, and linked test-parent confinement is not enforced. Existing Docker runner has readonly/network/capability/resource flags but no non-root user, swap bound or cancellation-safe wrapper.

Ruling: implement inline in the existing non-Git checkout, retaining a local ledger instead of Git-based skill scripts; user requested completing existing phase without planning pauses. Cost if wrong: no Git rollback, so preserve existing sources carefully and keep evidence.

Pre-flight shared interfaces: Task 2 live probes exercise Task 1 Docker command/wrapper; Task 3 uses the same Task 1 runner/images. Keep `SandboxResult` contract stable and record cancellation as cancellation, not a successful test. Task 4 audit consumes raw JSON from both probes and evaluator.

Task 1 progress: generated tests now enforce direct approval and execute through cancellation-safe Docker, with bounded shared stdout/stderr capture, non-root user, no automatic image pulls, memory+swap bound. Added regression for image-as-option injection including environment default. Python generation prompt now requests pytest, not JavaScript. Python-generated file naming supports pytest collection.

Task 2 initial live run: Linux Engine 28.4.0, both images built using minimal Dockerfile directory context. `docs/section6-20261017/isolation-report.json`: six in-container assertions passed (network, capabilities/non-root/privilege, root/workspace/env isolation, cgroups+CPU throttling, memory kill, bounded PID exhaustion), failure/timeout/output-limit/cancellation paths removed owned containers. No unrelated containers removed.

Task 3 diagnostic: initial model outputs used Python triple-quoted strings inside supposed JSON; raw captured response proved schema-invalid output, not a Python runner problem. Retained failed attempts and added schema-constrained JSON output to test generation per official llama.cpp API. Payload regression RED→GREEN; four Python generations now completed. Using original local GGUF only, no training. Task-owned temporary server PID 11384.

Ruling: separate model generation and Docker execution phases because combined Windows applications/WSL/model exhausted physical RAM and degraded speed. Stopped only the Docker Desktop instance started for this task after confirming no containers remained; will restart it after model generations complete. Cost if wrong: extra engine startup time, no data loss.

Independent reviewer (one, read-only) found six Important issues: Python coverage lost the test selector; early Docker CLI exit skipped cleanup; repeated cancellation left the cleanup wait; Windows reparse replacement race; coverage-only quality gate could accept source-text assertions; runtime errors could look like assertion failures. First four now have actual RED regressions and fixes; quality gate fixes use actual function-call evidence and structured exception identities. Windows directory handles use GENERIC_READ and deny write/delete sharing through file removal (READ_ATTRIBUTES alone did not prevent rename; corrected from observed failed test). POSIX uses anchored O_NOFOLLOW directory descriptors; a fully compromised same-user host remains outside the container threat boundary.

Final: minor (deferred): isolation verifier records Docker inspect settings but its boolean gate does not compare every setting; current saved inspect values must be audited alongside six runtime probes. This is not proof of all future versions or container-escape resistance.

Verification before final review fixes: backend 756 passed, 6 skipped, 2 pre-existing failures (notebook resume refresh, Windows refusal classification), 289.90 s under memory contention. Frontend 66 passed and build passed, existing >500kB bundle warning. Later focused and full runs still required after fixes.

## Resumption 2026-10-20 — reduced verification requested

The user explicitly requested fewer tests. This overrides repeating the full-suite step above: reuse valid raw evidence, run the remaining representative cases and only relevant regression checks. No second review or repeated live isolation campaign.

Authoritative recheck: no old evaluator or llama process remained; Docker engine was stopped and the old local sandbox images were absent. Rebuilt the trusted images. Runtime dependencies are still available in the configured Python; system Python lacks MCP, so API verification uses `.venv-pipelines`.

Node live API failure traced to Vite config bundling needing `.vite-temp` on the readonly root. Added a private, bounded, noexec/nosuid 32MiB tmpfs there; workspace stays readonly. Both Python and TypeScript HTTP generated-test validation now succeed, keep the selected source unchanged, do not collect unrelated deliberately failing tests, and remove temporary files. `api-validation-report.json` is the live evidence.

Executed the eight cached original generations once against buggy/fixed/mutant copies. Fixed-only TypeScript typechecks exposed a missing image dependency (`@types/node`), which was fixed in the image; only four typechecks were repeated, not 24 execution runs. Five of eight examples meet all quality gates initially. Three real model defects are retained: Python integration missing pytest import, TypeScript integration tuple inference, and TypeScript API port/arity errors. One recorded model repair per rejected case is in progress; no manual rewriting of generated assertions.

Focused post-review verification on 20/10: **29 passed**, 15.95s. Frontend production build passed (1606 modules, same >500kB chunk warning); no frontend test-suite repeat. Restored missing frontend dependencies with the lockfile and `npm ci --ignore-scripts`, without updating package versions.

Cancellation evidence identity checked against the actual audit row: `docker-1792254063963593300` used `isolation-project/test_slow.py`, not an unrelated concurrent container. Its removal and empty remaining_owned are documented. The previous live inspect/probe report remains valid for the unchanged Python isolation controls.

Owned repair server for this resumed session: PID 16492, original local GGUF, one parallel slot and 8192 context. Initial combined startup command was rejected before execution; a normal standalone model startup succeeded. No OS security settings or system restart performed.

## Final completion audit — 2026-10-20

1. Generated and actually executed all 8 representative projects (4 kinds x 2 languages), with real code and HTTP/ASGI calls; raw generations and rejected attempts retained.
2. Seven candidates satisfy real-call, fixed-pass, buggy/mutant-assertion-failure gates without mocks. The eighth is conclusively rejected (wrong HTTP port/arity), not accepted or left unexamined. Every test kind has accepted evidence. Repaired two Integration candidates; no manual assertion/code substitution.
3. Actual execution acceptance 7/8, TS compilation 3/4, statements coverage 100% for seven accepted fixed runs; missing coverage in the rejected case explicitly labelled runner_did_not_emit_coverage_JSON. Environment failures separated from model failures. Hash-checked cached evidence reused to avoid repeated runs; only changed Integration tests re-executed.
4. Linux Docker images built and live Python/Node generated-test API requests succeeded; final agent/UI/MCP sandbox tool also routes to Docker, never the host fallback. `tool-boundary-report.json` is a live positive check; denial regression RED→GREEN, 1 passed.
5. Six actual isolation probes plus timeout/failure/output/cancellation cleanup, live inspect and exact cancellation audit row. No orphan task containers; no unrelated resources removed. Previous live evidence retained, not needlessly repeated.

Ruling: completion is completion of the requested validation/resource-isolation work and measurement of model success/failure, not forcing a baseline model to obtain 100%. Keep the all-candidates quality gate red for the rejected sample. Cost if wrong: users might overread the completion badge, so the checklist and final report prominently state 7 accepted/1 rejected and no general accuracy claim.

Classifier review fix completed: real pytest `DID NOT RAISE` failure was incorrectly rejected as a runtime exception. Added one RED regression; classifier file 3 tests GREEN; reclassified existing raw output only. Runtime-error-at-assert and import-only false-pass regressions remain passing. No test-suite rerun to improve the score.

Final minimal checks: focused group 29 passed; subsequent classifier 3 passed and agent-boundary 1 passed; live agent version command passed with no remaining named container. Final frontend build passed after lockfile dependency restore. Pre-existing full-suite failures remain documented, not claimed fixed.

Declined review scope ruled: model quality judged from final measured 7/8 outcome, not assumed; broad container escapes/compromised hosts and other project sections remain outside this bounded phase; pre-existing full-suite failures remain outside these changes. Deferred minor: future isolation-verifier boolean gate should compare all inspect fields automatically; current recorded values were audited below.

All five section-6 checklist items are now checked with explicit evidence and limitations. No training, publishing, OS security weakening or new dataset changes.
