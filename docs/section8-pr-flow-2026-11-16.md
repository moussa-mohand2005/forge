# Section 8 — Git/PR assistance path and AI review, live (2026-11-16)

**Scope:** checklist section 8, item 4 (the Git/PR → Review → Tests → Quality →
Documentation → deploy-assist path on a test repository) and the local part of
item 2 (AI review for CI). Original local model only (Qwen2.5-Coder-7B-Instruct
Q4_K_M on `127.0.0.1:8080`); this shows the path works, not that the model's
answers are good.

## 1. PR path on a test repository

Driver: `scripts/pr_flow_walkthrough.py`. It builds a throwaway `demo-service`
git repo (committed `add()`, plus an uncommitted PR adding `divide()` with no
zero check) and calls the real platform functions. Raw report:
`docs/section8-pr-flow-2026-11-16.json`.

```bash
python scripts/pr_flow_walkthrough.py --output docs/section8-pr-flow-<date>.json
python scripts/pr_flow_walkthrough.py --validate-from docs/section8-pr-flow-<date>.json --approve-generated-test
```

The two phases exist because this machine cannot hold the model and Docker in
RAM comfortably together; the second phase runs the saved generated test.

| stage | needs | result |
|-------|-------|--------|
| git.inspect (status, diff), git.review | — | PR diff with `divide()` read, read-only |
| ci.plan | — | `pytest -q` discovered |
| quality.scan | — | completed |
| security.audit | — | 1 medium finding: unpinned Python dependency |
| workflows.inspect | — | 5 nodes ran |
| deploy.plan | — | targets `docker`, `github-actions`; approval required |
| review.analyze | model | completed, **0 findings** — it did not flag the missing zero-division guard |
| tests.generate | model | 2 tests, including `pytest.raises(ZeroDivisionError)` |
| docs.generate | model | Markdown documentation for `add` and `divide` |
| tests.validate | Docker | generated test run in the sandbox: **2 passed, exit 0** |

**First attempt, kept as `docs/section8-pr-flow-2026-11-16-attempt1.json`:** the
driver passed the file as `demo-service/calc.py`; the model then wrote
`from demo_service.calc import ...`, and the sandbox run failed at collection
(exit 2, `ModuleNotFoundError`). The driver now passes the path as seen from the
opened project (`calc.py`). The failure is useful evidence in itself: a wrong
generated test was caught by the isolated run instead of being accepted.

The sandbox image `forge-sandbox-python:latest` had to be rebuilt first
(`backend/sandbox-images/python.Dockerfile`); it was no longer present locally.

## 2. AI review for CI — local run of `scripts/ci_ai_review.py`

- **Real PR, read-only:** against `moussa-mohand2005/forge` PR #1 (71 changed
  files) the script stopped with "Review limited to 10 files; split PR rather
  than silently truncating". It refuses oversized input instead of reviewing a
  truncated diff. Output: `docs/section8-ai-review-live-pr1.json`.
- **Small diff, real model on loopback:** with the GitHub side replaced by a
  one-file fixture (the `divide()` change) and the model call left real, the
  review completed with one finding — `calc.py` line 6, severity high, "Division
  by zero is not handled" — and verdict `changes_requested`. The harness asserted
  that no token is passed on the model request. Output:
  `docs/section8-ai-review-fixture.json`.

The same model missed this defect through `analyze_file` in §1 and caught it
through the CI review prompt: one sample each, so this is an observation about
these two prompts, not a measured difference.

## 3. Still open in item 2

Running `.github/workflows/ai-review.yml` on GitHub was **not** done. It needs
the workflow on the default branch, the repository variable
`FORGE_TRUSTED_AI=true`, the `forge-ai-review` environment and a self-hosted
runner labelled `forge-trusted-review` registered on a machine with the model.
Those are repository and account changes that need the owner's decision; nothing
was pushed or registered.
