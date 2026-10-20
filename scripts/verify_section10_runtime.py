"""Live local LLMOps verification. No weight updates or training dataset reads."""
from __future__ import annotations
import asyncio
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.schemas import ChatRequest
from app.llm_client import stream_chat
from app.observability import trace_run, read_trajectories
from app.resource_metrics import ResourceMonitor, compute_task_cost
from app.experiment_manifest import build_experiment_manifest
from app.agent_workflow import AgentWorkflowRequest, run_agent_workflow
import httpx


async def main():
    result = {'scope': 'original local GGUF inference and tooling; no fine-tuning', 'training_executed': False}
    result['provenance'] = build_experiment_manifest()
    inputs = json.loads((ROOT / 'docs/section10-runtime-inputs-2026-10-16.json').read_text())
    for case in inputs['cases']:
        name, budget = case['name'], case['max_tokens']
        with trace_run('diagnostic'):
            started = time.perf_counter()
            events = []
            try:
                async for event in stream_chat(ChatRequest(message=case['message']), max_tokens=budget):
                    events.append({'type': event['type'], 'elapsed_ms': round((time.perf_counter()-started)*1000, 3)})
                outcome = 'completed'
            except Exception as error:
                outcome = getattr(error, 'code', type(error).__name__)
            result[name] = {'outcome': outcome, 'events': events, 'duration_ms': round((time.perf_counter()-started)*1000, 3)}
        print(name, outcome, result[name]['duration_ms'], flush=True)
    # One actual specialist consumes a real doc through an SDK subprocess.
    response = await run_agent_workflow(AgentWorkflowRequest(
        task='From the supplied document, give a very short summary of the supported import resolution. Do not execute anything.',
        agent_id='code-analysis', connector_calls=[{'name': 'documents.read', 'arguments': {
            'path': 'context-import-resolution-2026-10-16.md', 'max_output_chars': 1024}}]))
    result['workflow'] = {'steps': response.steps, 'status': response.result.status, 'usage': response.result.usage}
    result['trajectories'] = read_trajectories(limit=60)
    import app.sandbox as sandbox
    path = sandbox.PROJECT_ROOT / 'backend/runtime/telemetry/inference.jsonl'
    result['inference_records'] = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()[-3:]]
    result['cost_example'] = {'available': False, 'reason': 'No actual user tariff, currency or billing rate supplied. Configured numeric examples belong to unit tests, not billed costs.'}
    output = ROOT / 'docs/section10-live-runtime-2026-10-16.json'
    output.write_text(json.dumps(result, ensure_ascii=True, indent=2), encoding='utf-8')
    print(output, flush=True)


if __name__ == '__main__': asyncio.run(main())
