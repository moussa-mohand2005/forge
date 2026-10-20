# Forge five-minute demo runbook

This runbook is deliberately model-independent for the platform portion. It
does not open a browser and does not start Colab or a training job.

For the final browser-based acceptance pass, use
docs/manual-acceptance-checklist.md.

## Preparation

```powershell
& .\scripts\start-forge.ps1
```

Confirm Qwen, the API, and the frontend are available. If Qwen is not ready,
the platform smoke demo below still verifies the non-model workflow.

## Platform smoke demo

```powershell
python .\scripts\demo-smoke.py
```

The command creates a temporary local project and verifies CI-plan discovery,
quality findings, sensitive-filename detection, and the allowlisted tool
catalog. The temporary project is removed when the command exits.

## UI flow

1. Open a local project and select a source file.
2. Use `Analyze file` and show the structured findings.
3. Choose a test kind and use `Generate tests`.
4. Use `Inspect project`, review the CI plan, and approve one check.
5. Show the Sandbox result and coverage when generated-test validation is used.
6. Use `Scan quality`, `Security audit`, and `Metrics` to show bounded results.
7. Use the Git actions to inspect status, diff, and history; optionally run
   the AI Git review.
8. Open the Agents sidebar, choose a specialist, enter a task, and run it.
9. Repeat with `Auto · Orchestrator` to show routing, then use `Team review`
   to display the coordinated specialist results.
10. From a completed result, choose `Prepare file proposal`; review the diff
   and approve it explicitly before applying. Incomplete or partial results
   must be rerun first.

Do not present the local process Sandbox as strong container isolation. Docker
Sandbox is only a strong-isolation option after Docker Desktop Linux engine and
the configured image have been verified.
