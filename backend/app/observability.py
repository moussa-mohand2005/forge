"""Correlated, payload-free trajectories and generation timing context."""
from __future__ import annotations

import contextvars
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import wraps
import json
import math
import os
import re
import threading
import time
import uuid

import app.sandbox as sandbox

_trace = contextvars.ContextVar('forge_trace', default=None)
_span = contextvars.ContextVar('forge_span', default=None)
_generation = contextvars.ContextVar('forge_generation_metrics', default=None)
_server_props = contextvars.ContextVar('forge_server_props', default=None)
_root_state = contextvars.ContextVar('forge_root_state', default=None)
_lock = threading.Lock()
_IDS = re.compile(r'^[a-f0-9]{32}$')
_AGENTS = {'code-analysis', 'code-review', 'debugging', 'test-generation', 'documentation', 'devops'}
_TOOLS = {'documents.read', 'github.read', 'database.read', 'git.inspect', 'ci.plan', 'quality.scan',
          'security.audit', 'deploy.plan', 'project.manifest', 'context.select', 'audit.summary', 'sandbox.run', 'file.edit'}


def current_trace_id():
    inherited = os.getenv('FORGE_TRACE_ID', '')
    return _trace.get() or (inherited if _IDS.fullmatch(inherited) else None)


def current_span_id():
    inherited = os.getenv('FORGE_PARENT_SPAN_ID', '')
    return _span.get() or (inherited if _IDS.fullmatch(inherited) else None)


def trace_event(stage, status, *, duration_ms=None, agent_id=None, tool_name=None,
                approved=None, span_id=None, parent_span_id=None, error_code=None, details=None):
    event = {'timestamp': datetime.now(timezone.utc).isoformat(), 'trace_id': current_trace_id(),
             'span_id': span_id or _span.get(), 'parent_span_id': parent_span_id,
             'stage': stage if stage in {'request', 'workflow.agent', 'routing', 'agent.inference', 'tool',
                 'approval', 'retrieval', 'inference', 'generation.round', 'diagnostic', 'training'} else 'operation',
             'status': status if status in {'started', 'completed', 'failed', 'denied', 'cancelled', 'not_required'} else 'failed'}
    if duration_ms is not None and isinstance(duration_ms, (int, float)) and math.isfinite(duration_ms):
        event['duration_ms'] = max(0, round(duration_ms, 3))
    if agent_id in _AGENTS: event['agent_id'] = agent_id
    if tool_name in _TOOLS: event['tool_name'] = tool_name
    if type(approved) is bool: event['approved'] = approved
    if error_code in {'approval_required', 'validation_error', 'model_unavailable', 'model_timeout', 'cancelled'}:
        event['error_code'] = error_code
    if details:
        # Only producer-owned quantitative/hashed metadata. Never arbitrary caller dicts.
        allowed = {'round', 'prompt_tokens', 'completion_tokens', 'ttft_ms', 'prefill_ms', 'decode_ms',
                   'budget_ms', 'request_ms', 'tokens_per_second', 'manifest_id', 'prompt_sha256', 'status_code'}
        event['details'] = {k: v for k, v in details.items() if k in allowed and (
            (type(v) in (int, float) and math.isfinite(v)) or (k.endswith(('sha256', '_id')) and isinstance(v, str) and re.fullmatch(r'[a-f0-9]{32,64}', v)))}
        if stage == 'retrieval':
            mode = details.get('mode')
            if mode in ('none', 'bm25', 'graph', 'vector', 'bm25+graph', 'bm25+vector',
                        'graph+vector', 'bm25+graph+vector'):
                event['details']['mode'] = mode
            ids = details.get('chunk_ids')
            if isinstance(ids, list):
                event['details']['chunk_ids'] = [i for i in ids if type(i) is int and 0 < i < 2**63][:300]
            reserve = details.get('answer_reserve')
            if type(reserve) is int and 0 < reserve <= 8192:
                event['details']['answer_reserve'] = reserve
    if not event['trace_id']: return
    try:
        directory = sandbox.PROJECT_ROOT / 'backend/runtime/telemetry'
        directory.mkdir(parents=True, exist_ok=True)
        line = (json.dumps(event, ensure_ascii=True, allow_nan=False) + '\n').encode()
        # One append write per event also keeps short MCP child-process records together.
        with _lock:
            descriptor = os.open(directory / 'trajectories.jsonl', os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try: os.write(descriptor, line)
            finally: os.close(descriptor)
    except (OSError, TypeError, ValueError):
        pass  # Observability must not turn a successful operation into a failure.


@contextmanager
def trace_run(stage, *, agent_id=None, tool_name=None):
    root = _trace.set(current_trace_id() or uuid.uuid4().hex)
    parent = current_span_id()
    span_id = uuid.uuid4().hex
    token = _span.set(span_id)
    started = time.perf_counter()
    trace_event(stage, 'started', span_id=span_id, parent_span_id=parent, agent_id=agent_id, tool_name=tool_name)
    state = {'status': 'completed', 'usage': {'input_tokens': 0, 'output_tokens': 0}, 'usage_complete': True, 'manifest_ids': []}
    state_token = _root_state.set(state) if _root_state.get() is None else None
    try:
        yield state
    except BaseException as error:
        state['status'] = 'cancelled' if isinstance(error, (GeneratorExit, KeyboardInterrupt)) or type(error).__name__ == 'CancelledError' else 'failed'
        raise
    finally:
        if state['status'] in {'failed', 'cancelled'} and _root_state.get() is not None:
            _root_state.get()['status'] = state['status']
        trace_event(stage, state['status'], duration_ms=(time.perf_counter()-started)*1000,
                    span_id=span_id, parent_span_id=parent, agent_id=agent_id, tool_name=tool_name)
        _span.reset(token)
        _trace.reset(root)
        if state_token is not None: _root_state.reset(state_token)


def observed(stage):
    def decorate(function):
        @wraps(function)
        async def invoke(*args, **kwargs):
            request = args[0] if args else None
            agent = getattr(request, 'agent_id', None)
            tool = getattr(request, 'name', None)
            with trace_run(stage, agent_id=agent, tool_name=tool) as state:
                result = await function(*args, **kwargs)
                if isinstance(result, dict):
                    details = result.get('result', {})
                    if isinstance(details, dict) and (details.get('ok') is False or details.get('status') in {'error', 'unavailable', 'failed', 'rejected'}):
                        state['status'] = 'failed'
                return result
        return invoke
    return decorate


def set_generation_metrics(value):
    _generation.set(value)


def take_generation_metrics():
    value = _generation.get()
    _generation.set(None)
    return value


def annotate_generation_metrics(values):
    value = _generation.get()
    if value is not None:
        for key in ('visible_ttft_ms', 'visible_ttft_scope'):
            if key in values: value[key] = values[key]


def set_server_props(value):
    _server_props.set(value)


def get_server_props():
    return _server_props.get()


def add_task_usage(usage, manifest_id, usage_complete=True):
    state = _root_state.get()
    if state is None: return
    if usage_complete is not True: state['usage_complete'] = False
    for source, target in (('prompt_tokens', 'input_tokens'), ('completion_tokens', 'output_tokens')):
        value = usage.get(source)
        if type(value) is int and value >= 0: state['usage'][target] += value
    if manifest_id not in state['manifest_ids']: state['manifest_ids'].append(manifest_id)


def _write_task(report):
    try:
        directory = sandbox.PROJECT_ROOT / 'backend/runtime/telemetry'
        directory.mkdir(parents=True, exist_ok=True)
        with _lock, (directory / 'tasks.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(report, allow_nan=False) + '\n')
    except (OSError, ValueError, TypeError): pass


def read_task_reports(limit=20):
    path = sandbox.PROJECT_ROOT / 'backend/runtime/telemetry/tasks.jsonl'
    if not path.is_file(): return {'tasks': [], 'window': 'last_2MiB'}
    with path.open('rb') as stream:
        start = max(0, path.stat().st_size - 2*1024*1024)
        stream.seek(start)
        if start: stream.readline()
        text = stream.read(2*1024*1024).decode('utf-8', errors='replace')
    tasks = []
    for line in text.splitlines():
        try: value = json.loads(line)
        except ValueError: continue
        if isinstance(value, dict): tasks.append(value)
    return {'tasks': tasks[-min(max(int(limit), 1), 100):], 'window': 'last_2MiB'}


def read_trajectories(trace_id=None, limit=200):
    if trace_id is not None and not _IDS.fullmatch(trace_id):
        raise ValueError('Invalid trace ID')
    limit = min(max(int(limit), 1), 500)
    path = sandbox.PROJECT_ROOT / 'backend/runtime/telemetry/trajectories.jsonl'
    if not path.is_file(): return {'events': [], 'window': 'last_2MiB', 'limit': limit}
    with path.open('rb') as stream:
        size = path.stat().st_size
        start = max(0, size - 2 * 1024 * 1024)
        stream.seek(start)
        if start: stream.readline()
        lines = stream.read(2 * 1024 * 1024).decode('utf-8', errors='replace').splitlines()
    rows = []
    for line in lines:
        try: event = json.loads(line)
        except ValueError: continue
        if isinstance(event, dict) and (trace_id is None or event.get('trace_id') == trace_id): rows.append(event)
    return {'events': rows[-limit:], 'window': 'last_2MiB', 'limit': limit}


class TrajectoryMiddleware:
    """ASGI wrapper covers the entire response stream, not just response headers."""
    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope.get('method') != 'POST':
            await self.app(scope, receive, send); return
        with trace_run('request') as state:
            started = time.perf_counter()
            monitor = None
            if scope.get('method') == 'POST':
                try:
                    from app.resource_metrics import ResourceMonitor
                    pid = os.getenv('FORGE_MODEL_SERVER_PID', '')
                    monitor = ResourceMonitor(pid=int(pid) if pid.isdecimal() and int(pid) > 0 else None)
                    monitor.start()
                except Exception: monitor = None
            scope.setdefault('state', {})['request_id'] = current_trace_id()
            async def traced_send(message):
                if message['type'] == 'http.response.start':
                    code = message['status']
                    state['status'] = 'completed' if code < 400 else 'failed'
                    trace_event('request', 'started', details={'status_code': code})
                await send(message)
            try:
                await self.app(scope, receive, traced_send)
            except BaseException:
                state['status'] = 'failed'
                raise
            finally:
                if monitor is not None:
                    try: resources = monitor.stop()
                    except Exception: resources = {'available': False, 'reason': 'resource_sampling_failed'}
                    duration = time.perf_counter() - started
                    from app.resource_metrics import compute_task_cost
                    try: cost = compute_task_cost(duration, state['usage'] if state['usage_complete'] else {}, resources.get('energy', {}).get('kwh'),
                                                energy_coverage=resources.get('energy'))
                    except ValueError: cost = {'available': False, 'total': None, 'reason': 'invalid_server_cost_configuration'}
                    _write_task({'trace_id': current_trace_id(), 'status': state['status'], 'duration_ms': round(duration*1000, 3),
                        'timestamp': datetime.now(timezone.utc).isoformat(), 'usage': state['usage'],
                        'usage_complete': state['usage_complete'], 'usage_scope': 'known_server_counts; not an estimate of missing usage', 'resources': resources,
                        'cost': cost, 'manifest_ids': state['manifest_ids'], 'scope': 'full_HTTP_response_including_routing_tools_and_stream'})
