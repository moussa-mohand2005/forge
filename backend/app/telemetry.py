"""Privacy-preserving inference metrics for local LLMOps checks."""

from __future__ import annotations

import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import app.sandbox as sandbox
from app.observability import current_trace_id, take_generation_metrics, get_server_props, trace_event, add_task_usage, read_trajectories, read_task_reports
from app.resource_metrics import compute_task_cost
from app.experiment_manifest import build_experiment_manifest


def _metrics_path() -> Path:
    directory = sandbox.PROJECT_ROOT / "backend" / "runtime" / "telemetry"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "inference.jsonl"


def record_inference(*args, **kwargs) -> None:
    """Best-effort only: persistence/provenance failures never change inference."""
    try:
        _record_inference(*args, **kwargs)
    except Exception:
        return


def _record_inference(
    kind: str,
    model: str,
    usage: dict[str, int],
    latency_ms: int,
    status: str,
    *,
    prompt_version: str | None = None,
    dataset_version: str | None = None,
    quantization: str | None = None,
    context_limit: str | None = None,
    route: str | None = None,
    agent_id: str | None = None,
    tool_name: str | None = None,
    timing_info: dict | None = None,
) -> None:
    timing = timing_info if timing_info is not None else take_generation_metrics()
    if timing and timing.get('known_usage'):
        usage = timing['known_usage']
    manifest = build_experiment_manifest(inference_settings=(timing or {}).get('settings'), server_props=get_server_props())
    if timing and timing.get('prompt_sha256'):
        manifest['prompt'] = {'sha256': timing['prompt_sha256'], 'reason': None, 'scope': 'ordered_system_messages_json'}
        import hashlib
        manifest.pop('manifest_id', None)
        manifest['manifest_id'] = 'sha256:' + hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    metadata = manifest['model'].get('metadata') or {}
    resources = (timing or {}).get('resources')
    try:
        cost_usage = usage if (timing or {}).get('usage_complete') is not False else {}
        cost = compute_task_cost((timing or {}).get('request_ms', latency_ms) / 1000,
            usage={'input_tokens': cost_usage.get('prompt_tokens'), 'output_tokens': cost_usage.get('completion_tokens')},
            energy_kwh=(resources or {}).get('energy', {}).get('kwh'),
            energy_coverage=(resources or {}).get('energy'))
    except ValueError:
        cost = {'available': False, 'total': None, 'reason': 'invalid_server_cost_configuration'}
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "kind": kind,
        "model": 'artifact:' + manifest['model']['sha256'] if manifest['model']['sha256'] else None,
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "completion_tokens": usage.get("completion_tokens", 0),
        "usage_complete": (timing or {}).get('usage_complete'),
        "usage_scope": (timing or {}).get('usage_scope', 'caller_reported_counts'),
        "latency_ms": max(0, latency_ms),
        "status": status,
        "model_version": manifest['model']['artifact_id'],
        "prompt_version": prompt_version or (timing or {}).get('prompt_sha256'),
        "dataset_version": manifest['dataset']['artifact_id'],
        "quantization": metadata.get('quantization'),
        "context_limit": (get_server_props() or {}).get('default_generation_settings', {}).get('n_ctx'),
        "route": route or kind,
        "agent_id": agent_id,
        "tool_name": tool_name,
        "trace_id": current_trace_id() or (timing or {}).get('trace_id'),
        "timing": timing,
        "resources": resources,
        "cost": cost,
        "manifest_id": manifest['manifest_id'],
        "provenance": manifest,
    }
    # Task accounting must not depend on the inference log being writable.
    add_task_usage(usage, manifest['manifest_id'], (timing or {}).get('usage_complete', bool(usage)))
    try:
        with _metrics_path().open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + "\n")
        trace_event('inference', status, agent_id=agent_id, details={
            'manifest_id': manifest['manifest_id'].removeprefix('sha256:'),
            'prompt_tokens': usage.get('prompt_tokens', 0), 'completion_tokens': usage.get('completion_tokens', 0)})
    except OSError:
        # Telemetry must never make a local inference request fail.
        return


def metrics_summary() -> dict[str, Any]:
    events: list[dict[str, Any]] = []
    path = _metrics_path()
    if path.is_file():
        with path.open('rb') as stream:
            start = max(0, path.stat().st_size - 4 * 1024 * 1024)
            stream.seek(start)
            if start: stream.readline()
            lines = stream.read(4 * 1024 * 1024).decode('utf-8', errors='replace').splitlines()[-1000:]
        for line in lines:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict):
                events.append(event)

    kind_counts = Counter(str(event.get("kind", "unknown")) for event in events)
    status_counts = Counter(str(event.get("status", "unknown")) for event in events)
    latency_values = [int(event.get("latency_ms", 0)) for event in events]
    manifest = events[-1] if events else {}
    by_kind_detail: dict[str, dict[str, Any]] = {}
    for kind in sorted(kind_counts):
        kind_events = [event for event in events if str(event.get("kind", "unknown")) == kind]
        kind_latencies = [int(event.get("latency_ms", 0)) for event in kind_events]
        kind_completed = sum(event.get("status") == "completed" for event in kind_events)
        by_kind_detail[kind] = {
            "requests": len(kind_events),
            "completed": kind_completed,
            "success_rate": round(kind_completed / len(kind_events), 4) if kind_events else 0.0,
            "average_latency_ms": round(sum(kind_latencies) / len(kind_latencies)) if kind_latencies else 0,
            "prompt_tokens": sum(int(event.get("prompt_tokens", 0)) for event in kind_events),
            "completion_tokens": sum(int(event.get("completion_tokens", 0)) for event in kind_events),
        }
    completed = status_counts.get("completed", 0)
    phases = {}
    for row in read_trajectories(limit=500)['events']:
        if row.get('status') == 'started' or 'duration_ms' not in row: continue
        phase = phases.setdefault(row['stage'], {'count': 0, 'failed': 0, 'total_ms': 0.0})
        phase['count'] += 1
        phase['failed'] += row.get('status') in {'failed', 'cancelled', 'denied'}
        phase['total_ms'] += row['duration_ms']
    for phase in phases.values(): phase['average_ms'] = round(phase['total_ms']/phase['count'], 3)

    def aggregate(field: str) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        keys = sorted({str(event.get(field)) for event in events if event.get(field)})
        for key in keys:
            selected = [event for event in events if str(event.get(field)) == key]
            latencies = [int(event.get("latency_ms", 0)) for event in selected]
            count_completed = sum(event.get("status") == "completed" for event in selected)
            result[key] = {
                "requests": len(selected),
                "completed": count_completed,
                "success_rate": round(count_completed / len(selected), 4) if selected else 0.0,
                "average_latency_ms": round(sum(latencies) / len(latencies)) if latencies else 0,
                "prompt_tokens": sum(int(event.get("prompt_tokens", 0)) for event in selected),
                "completion_tokens": sum(int(event.get("completion_tokens", 0)) for event in selected),
            }
        return result

    return {
        "events": len(events),
        "window": "last_1000_events",
        "by_kind": dict(sorted(kind_counts.items())),
        "by_status": dict(sorted(status_counts.items())),
        "prompt_tokens": sum(int(event.get("prompt_tokens", 0)) for event in events),
        "completion_tokens": sum(int(event.get("completion_tokens", 0)) for event in events),
        "average_latency_ms": round(sum(latency_values) / len(latency_values)) if latency_values else 0,
        "completed": completed,
        "success_rate": round(completed / len(events), 4) if events else 0.0,
        "by_kind_detail": by_kind_detail,
        "by_route": aggregate("route"),
        "by_agent": aggregate("agent_id"),
        "by_tool": aggregate("tool_name"),
        "last_event_at": events[-1].get("timestamp") if events else None,
        "phase_timings": phases,
        "phase_scope": "overlapping nested spans, not additive; bounded last 500 trajectory events",
        "latest_tasks": read_task_reports(5)['tasks'],
        "verified_provenance": manifest.get('provenance'),
        "timing_summary": {
            'ttft_observed_requests': sum(isinstance((event.get('timing') or {}).get('ttft_ms'), (int, float)) for event in events),
            'average_ttft_ms': _timing_average(events, 'ttft_ms'),
            'average_visible_ttft_ms': _timing_average(events, 'visible_ttft_ms'),
            'average_tokens_per_second': _timing_average(events, 'tokens_per_second'),
            'observed_generation_rounds': sum((event.get('timing') or {}).get('round_count', 0) for event in events),
            'unavailable_values_are_not_zero': True,
        },
        "experiment_manifest": {
            "model_version": manifest.get("model_version"),
            "prompt_version": manifest.get("prompt_version"),
            "dataset_version": manifest.get("dataset_version"),
            "quantization": manifest.get("quantization"),
            "context_limit": manifest.get("context_limit"),
        },
    }


def _timing_average(events, key):
    values = [(event.get('timing') or {}).get(key) for event in events]
    values = [value for value in values if type(value) in (float, int)]
    return round(sum(values)/len(values), 3) if values else None
