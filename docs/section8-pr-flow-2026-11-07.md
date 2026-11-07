# Section 8 — Git/PR assistance path walkthrough (2026-11-07)

**Scope:** Checklist section 8, item 4 — exercise the Git/PR → Review → Tests →
Quality → Documentation → deploy-assist path on a test repository.

Reproducible driver: `scripts/pr_flow_walkthrough.py`. It builds a throwaway
`demo-service` git repo (committed `add()` baseline plus an uncommitted PR that
adds `divide()` and its test) and drives the real platform functions against it.
Model- and Docker-backed stages run only when those services are up; otherwise
they are recorded as `pending` with the reason, so the same command yields a
full run once `llama-server` and Docker are started.

Raw report: `docs/section8-pr-flow-2026-11-07.json`.

## Current run (local model server and Docker not running)

Model-free backbone — all `ran` with concrete output:

| stage | evidence |
|-------|----------|
| git.inspect [status] / [diff] | PR diff shows the new `divide()` (read-only `git status`/`git diff`) |
| git.review | diff review context assembled from the working tree |
| ci.plan | discovered check `['pytest', '-q']` |
| quality.scan | source metrics scan completed |
| security.audit | flagged a medium finding: unpinned Python dependency in `requirements.txt` |
| workflows.inspect | orchestrated nodes `git_status, ci_plan, quality_scan, security_audit, project_manifest` |
| deploy.plan | targets `['docker', 'github-actions']` detected from Dockerfile + `.github/workflows` |

Pending stages (blocked only by local services, not by data):

| stage | reason |
|-------|--------|
| review.analyze | local model server (llama-server) is not running |
| tests.generate | local model server (llama-server) is not running |
| tests.validate | requires Docker; generated-test execution never falls back to the host |

## Completing the full path

Start the local model and Docker, then re-run the same command:

```powershell
& .\scripts\start-forge.ps1
# and start Docker Desktop's Linux engine (see README sandbox section)
python scripts/pr_flow_walkthrough.py --output docs/section8-pr-flow-<date>.json
```

The Review and Tests stages will then run through the configured local model,
and generated-test execution will run inside the Docker sandbox. This walkthrough
is CI/flow verification only; it is not a claim about model answer quality.
