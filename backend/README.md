# Forge local API

This FastAPI service is the private bridge between the Forge browser interface and the local Qwen model running through llama.cpp. It does not use Ollama and only calls `127.0.0.1`.

## Run

First run llama-server on port 8080, then start this API:

```powershell
cd "<project-root>\backend"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Endpoints

- Model access: `/api/model/status`, `/api/chat`, `/api/analyze`, and `/api/tests/generate`.
- Agents: `/api/agents`, `/api/agents/run`, `/api/agents/team`, and `/api/workflows/agent`.
- Project inspection: `/api/project/manifest`, `/api/workflows/inspect`, `/api/quality/scan`, `/api/security/audit`, `/api/git/inspect`, and `/api/ci/plan`.
- Test workflow: `/api/tests/validate` and `/api/tests/analyze-failure`.
- Controlled actions: `/api/sandbox/run`, `/api/sandbox/docker/run`, and `/api/files/edit`; each requires explicit approval.
- Operations: `/api/metrics/summary`, `/api/project/report`, `/api/benchmarks/compare`, `/api/deploy/plan`, `/api/tools`, and `/api/tools/call`.

Model-backed routes return HTTP 503 with startup guidance when llama-server is unavailable. Read-only project tools and model-free reports remain usable without it.

## Test

```powershell
cd "<project-root>"
python -m pytest backend/tests -q
```
