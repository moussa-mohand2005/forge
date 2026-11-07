# Section 8 — deploy-assist scenario (2026-11-07)

**Scope:** Checklist section 8, item 5 — document and exercise a realistic
deploy-assist scenario with its risks, conditions and approvals. Full automated
deployment is explicitly **not** a requirement and is **never executed** by the
platform.

The deploy planner (`backend/app/deploy.py`, `POST /api/deploy/plan`) is
read-only: it inspects the workspace and returns deployment *targets*, *checks*,
*proposed commands*, *warnings* and a mandatory `approval_required: true` gate.
It never runs a build, push or publish command. Reproduce with
`scripts/deploy_scenario.py`; raw output in
`docs/section8-deploy-scenario-2026-11-07.json`.

## The scenario

1. A pull request is opened and its CI is green (see the item-1 evidence —
   remote CI is bound to the exact commit/run before any success is trusted).
2. The developer asks Forge for deploy assistance. Forge returns a **plan**,
   not an action: what could be built/run, which pre-deploy checks apply, and
   which risks need review.
3. The developer reviews the risks and conditions below and **approves**. The
   actual build/push/publish is performed by the developer or their own
   pipeline — Forge does not run it.

## Exercised plans (real output, three project shapes)

| workspace | targets | pre-deploy checks | proposed commands (not run) | approval |
|-----------|---------|-------------------|-----------------------------|----------|
| node-web-app (package.json + Dockerfile + workflow) | docker, github-actions, node | `npm test`, `npm run build` | `npm run build`, `npm start`, `docker build .` | required |
| python-service (Dockerfile + docker-compose) | docker | — | `docker build .`, `docker compose up --build` | required |
| library-no-deploy (pyproject only) | — | — | — (none proposed) | required |

## Risks, conditions and approvals

- **Every plan requires human approval.** `approval_required` is always `true`
  and each plan carries: "This is a read-only plan. Human approval is required
  before any build, push, or publish command." A model- or caller-supplied
  "approved" flag is never authority for the platform to execute a deployment.
- **GitHub Actions secrets/permissions.** When a workflow is detected the plan
  warns: "GitHub Actions workflow detected; review permissions and secrets
  before publishing." Deploy workflows often hold registry/cloud credentials;
  review `permissions:` scope and secret exposure before enabling publish.
- **Proposed commands are suggestions.** `docker build`, `npm run build`,
  `docker compose up` etc. are listed for the human to run deliberately; the
  platform neither runs nor stages them. Running them can push images or start
  services, so they are gated behind the approval above.
- **No deployable artifacts.** For a library with nothing to deploy the plan
  proposes nothing and says so, rather than inventing a target.
- **Condition: green, commit-bound CI first.** Deployment should follow a CI
  run that is verified green for that exact commit (item 1 + item 3), not a
  stale or mismatched run.

## Boundary

This is read-only planning and a documented human-approval workflow. Full
automated deployment is out of scope and is not implemented; nothing here runs
a build, push or publish. It is not a claim about model answer quality.
