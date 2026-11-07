# Section 8 — remote CI display bound to the correct commit/run (2026-11-07)

**Scope:** Checklist section 8, item 3 — the assistant's remote-CI panel must
bind a GitHub Actions result to the exact repository/commit/run it was asked
about, and keep it distinct from local checks and plans. A stale or
wrong-commit green run must never be shown as verified success.

## Implementation

- Backend `backend/app/remote_ci.py` (`inspect_remote_ci`): read-only GitHub
  lookup gated by the `FORGE_GITHUB_REPOSITORIES` allowlist and
  `FORGE_GITHUB_TOKEN`. It reports `matched` only when run id, `head_sha`,
  repository full name and workflow path (`.github/workflows/ci.yml`) all agree;
  otherwise `mismatch` (success and artifacts withheld) or `unavailable`
  (no request sent).
- Frontend `frontend/src/components/RemoteCIStatus.tsx`:
  - `RemoteCIResultView` shows success + artifacts only for `matched`; for
    `mismatch` it renders "No CI success verified for this commit. Local checks
    and plans are separate."
  - `isCurrentCIResult(result, repository, commit, run)` guards rendering so a
    result from a previous lookup is not shown after the inputs change (stale
    display prevention). The inputs are also cleared on every edit.

## Verification

Frontend: `npm test -- --run` → 70 passed (11 files), including four
`isCurrentCIResult` cases (match, wrong commit, wrong repo, wrong run);
`npm run build` succeeds (TypeScript typecheck clean).

Live end-to-end against the real green run (repo `moussa-mohand2005/forge`,
run `42298793640`, commit `a39c5e49a52467e954161c925767e85753b91915`):

| case | input | binding | conclusion | artifacts |
|------|-------|---------|-----------|-----------|
| matched | real repo + run + commit | `matched` | `success` | 3 |
| mismatch | real run, wrong commit (`b`×40) | `mismatch` | — | 0 (withheld) |
| unavailable | repo not in allowlist | `unavailable` | — | 0 (no request sent) |

This confirms a wrong-commit run — even a green one — is never reported as
verified success. This is CI provenance binding only, not a claim about model
quality.
