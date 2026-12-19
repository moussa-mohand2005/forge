# Forge five-minute demo runbook

Use the [manual acceptance checklist](manual-acceptance-checklist.md) for a
separate acceptance pass. The times below are targets for rehearsal.

## Preparation

```powershell
& .\scripts\start-forge.ps1
& .\scripts\build-sandbox-images.ps1
```

Start Docker Desktop first. Confirm Qwen, the API and the frontend are healthy.
Open `sample-frontend-app` and select a source file. Before recording, generate
and review a test on the same project so the recording can show the result even
if local inference exceeds its allotted time. Label any precomputed result.

## Platform smoke demo

```powershell
python .\scripts\demo-smoke.py
```

The command creates a temporary local project and verifies CI-plan discovery,
quality findings, sensitive-filename detection, and the allowlisted tool
catalog. The temporary project is removed when the command exits.

## UI flow

| Time | What to show |
| --- | --- |
| 0:00–0:45 | Open the project. Select a file and show the editor, workflow bar and Forge panel. |
| 0:45–1:45 | Show an analysis or review result. Open a verified finding and explain what the developer should inspect. |
| 1:45–3:00 | Open a generated test, review the code, approve its Docker run and show the result and coverage. |
| 3:00–4:15 | Open Quality and Git & CI. Show the discovered checks and distinguish the local run result from the remote CI result tied to a commit. |
| 4:15–5:00 | Open Research Results. Compare base and LoRA on one metric, then state what that metric measures. |

Do not present the local process Sandbox as strong container isolation. Docker
Sandbox is only a strong-isolation option after Docker Desktop Linux engine and
the configured image have been verified.
