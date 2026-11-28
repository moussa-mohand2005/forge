# Section 13 — clean install on the demo laptop (28/11/2026)

The demo runs on the project laptop (Windows 10, 16 GB RAM, CPU only). To check that the delivery
works from scratch without touching the working folder, the exact set of files that Git would publish
(`git ls-files --cached --others --exclude-standard`: 797 files, 8.6 MB; nothing committed or pushed)
was copied to a new folder `%USERPROFILE%\Downloads\forge-clean-install`, and only the README steps
were followed. Logs: `docs/section13-clean-install-20261128/`.

| Step | Result |
|---|---|
| New venv (Python 3.13) + `pip install -r backend/requirements.txt` | OK (180 MB venv) |
| `npm ci` in `frontend/` | OK; npm warned that the `esbuild` postinstall script was not approved (`npm approve-scripts`), which did not affect tests or build |
| Backend tests | **678 passed, 7 skipped, 0 failed** (the three `test_quality_metrics` failures of the old working venv pass here: `radon` is in `requirements.txt`) |
| Frontend tests | **70 / 70** |
| Production build (`npm run build`) | OK in 5 s (Vite warns that one chunk is > 500 kB) |
| `scripts/start-forge.ps1 -LoraPath …` | llama-server, API and frontend all healthy; adapter loaded with global scale 0; the script found the new `.venv` by itself |
| `/api/model/status` | connected, `forge-lora-v3-f16.gguf`, adapter on 5 agents |
| Real agent request (devops: "show the free space on all filesystems") | `df -h` in 33 s, model reported as `… + LoRA forge-lora-v3-f16` |
| `scripts/stop-forge.ps1` | all three services stopped |
| Docker sandbox readiness (Docker Desktop 28.4.0) | ready; 51 sandbox / Docker / generated-test tests passed |

Not covered: GitHub CI on the published branch (nothing was pushed; the last remote CI run is on the
older branch state), and the model files themselves, which were reused from `%USERPROFILE%\Models`
(their sources and SHA-256 are in `docs/obtaining-artifacts.md`). Model and Docker cannot run at the
same time comfortably on 16 GB, so the demo should start Docker only for the sandbox step.
