"""Deployment-assistance dry run; never builds/pushes/publishes an image."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.deploy import DeployPlanRequest, build_deploy_plan  # noqa: E402
from app.docker_sandbox import DockerSandboxRequest, run_docker_sandbox  # noqa: E402

folder = 'docs/section8-20261020/deploy-demo'
plan = build_deploy_plan(DeployPlanRequest(workspace_path=folder))
checks = []
for command in (['npm', 'test'], ['npm', 'run', 'build']):
    checks.append(run_docker_sandbox(DockerSandboxRequest(
        workspace_path=folder, command=command, approved=True, timeout_seconds=60)).model_dump())
report = {'scenario': 'Node HTTP app with /health and a candidate Dockerfile',
          'plan': plan.model_dump(), 'checks': checks,
          'passed': plan.approval_required and plan.mutating is False and all(check['status'] == 'completed' for check in checks),
          'deployment_executed': False, 'image_built': False, 'external_service_created': False,
          'risks': ['Review base image identity and dependency provenance before building.',
                    'Provide trusted TLS/reverse proxy, runtime secrets and firewall rules before production.',
                    'Approve target, cost, credentials and rollback plan before any publish or deployment.'],
          'rollback_plan': 'Retain prior immutable image digest and configuration; on failed health check restore previous deployment. No deployment performed here.'}
output = ROOT / 'docs/section8-20261020/deploy-assistance-report.json'
output.write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps({key: report[key] for key in ('passed', 'deployment_executed', 'image_built')}))
raise SystemExit(0 if report['passed'] else 1)
