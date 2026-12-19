# Section 13 — VS Code-style UI acceptance (13 Dec 2026)

## Scope and environment

The Forge React app was opened at `http://127.0.0.1:5173/` against the local FastAPI service at `http://127.0.0.1:8000/`. The test project was `forge-ui-demo`, with `tax.py` selected. Qwen was healthy on port 8080. The stale Uvicorn reload process on port 8000 did not answer requests. It was restarted without reload and `/api/health` returned 200 before the UI walkthrough.

Static verification after the edits: `npx tsc --noEmit`, Python `py_compile` of the changed API modules, and `git diff --check` completed successfully. No test suite or production build was run; `docs/forge-development-progress.md` requires an explicit instruction for those operations. The user deferred Docker validation until later.

## Observed in the live UI

| Step | Result |
| --- | --- |
| Workspace layout | Activity Bar, Explorer, file tabs/editor, Forge side panel, six result tabs and fixed project/connection status were visible. The workflow bar wraps its actions so CI/deploy and the test kind remain reachable in a narrow editor. Left/right/bottom splitters increased by 16 px through their keyboard controls and were restored. A proposal opened in a distinct active Diff tab in the central editor; Back to editor restored the code. |
| Analyze | Clicking **Analyze** for `tax.py` changed the step to running, then done. The AI card identified its model and showed one medium finding at `tax.py:1`. Clicking **Open line** focused the editor and selected line 1 (selection 0–29). The finding about negative prices is a model suggestion, not a confirmed defect. |
| Workflow states | Ready, running and done appeared during analysis/test generation. A review on the `test` folder with no Git repository ended in a visible failed state and “Git repository not detected.” Missing source file and missing Docker image disabled relevant steps with an explanatory title. |
| Generate tests | Clicking **Generate tests** with Unit selected changed the step to running, then done. The chat card displayed four pytest cases, their explanation, and the full generated code before any execution. The generated negative-price case expects a `ValueError`; the present function does not raise it, so this test needs review. |
| Docker readiness | The generated-test card displayed `forge-sandbox-python:latest is missing. Build sandbox images first.` Its Run button and the workflow Run tests step were disabled with this reason. Docker Engine responded, but `docker image ls` had no images. No generated tests were run. |
| Proposal review | An existing, unapplied proposal to replace `cart.py` displayed side-by-side before/after code with Apply and Cancel. It also opened in a central Diff tab. Clicking Cancel displayed “No files were changed.” Apply, version conflict and retest were not exercised. |
| Quality | **Scan quality** returned a visible completed scan of four files, zero findings, source measurements, and explicit partial-measurement limits. |
| Security | **Security audit** returned five files checked and one medium finding about an unpinned dependency in `requirements.txt`, with path, line, reason and suggestion. |
| Git/CI | The tab displayed status/diff/history/review/check/deploy actions. The demo folder has no Git HEAD/origin, so current-commit CI correctly showed no verified remote result and explained the requirement. Switching to the Forge project in the live UI showed its exact HEAD `2c8c3288a1a3`, `origin`, Git status, diff and history. It correctly withheld a remote result because `FORGE_GITHUB_REPOSITORIES` was not configured. |
| Deploy assistance | A local plan appeared with an explicit “nothing deployed” label and approval requirement. Its selected-file test gate showed no passing test and its exact-commit remote CI gate showed no verified success. The demo had no deployment artifacts. The Forge project detected a GitHub Actions target with a workflow warning and no deployment command. The four preflight steps and “no commands proposed” message were rechecked in the live UI. |
| Monitoring/Audit | Metrics loaded latency, TTFT, tokens, route/agent counts and task resource details. Audit loaded operation/status counts and trace events with tool, approval and trace IDs. The analysis and test-generation cards now show the model and explicit base/LoRA status in the live UI. Historical messages without metadata say that it is unavailable. |
| Research Results | The separate page rendered all five comparisons and limitations at desktop width. Its link target was rechecked in the live UI after correction and points at the backend port. The evidence endpoint returned Markdown for `model-choice` and 404 for an unlisted slug. |

## Outstanding acceptance as of 13 December

- Build both sandbox images when the disk can accommodate them, then review and approve the generated test, observe pass/fail, collection output and coverage, explain failure, apply one reviewed fix and rerun. On this date C: had about 2.6 GB free. The earlier cleanup intentionally removed Docker images; rebuilding them now could consume the remaining space.
- Exercise a pending *existing-file* proposal through Apply confirmation, version conflict, then rerun. Side-by-side diff and Cancel were checked live on `cart.py` without changing the file.
- Capture screenshots of the final walk-through. The wrapped workflow bar was visually checked at desktop width; all six actions and the test kind were visible.
- Inspect Git status/diff/history and current-commit CI on a Git repository that is configured for GitHub lookup. Do not call a local plan a remote CI pass.
- Time the 5-minute demo; the outline below is a target, not a measured run.

## Five-minute demo outline (untimed)

| Time target | Action |
| --- | --- |
| 0:00–0:40 | Open the demo project and identify Explorer, editor, Forge panel and workflow strip. |
| 0:40–1:30 | Analyze `tax.py`, open a finding at its line, explain that AI suggestions need review. |
| 1:30–2:35 | Generate unit tests, review code, check Docker readiness, then approve sandbox run when images exist. |
| 2:35–3:30 | Show test result and coverage, a reviewed diff, Apply/Cancel and rerun. |
| 3:30–4:20 | Open Quality, Security, Git & CI, the deployment plan and audit trace. |
| 4:20–5:00 | Open Research Results; show base versus fine-tuned result and its limitation/evidence. |
