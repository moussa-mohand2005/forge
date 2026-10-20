import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
import app.sandbox as sandbox


def test_request_tool_denial_and_result_share_trace_without_payload(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, 'PROJECT_ROOT', tmp_path)
    client = TestClient(app)
    response = client.post('/api/tools/call', json={'name': 'file.edit', 'approved': False,
        'payload': {'file_path': 'sensitive-source.txt', 'expected_text': 'PASSWORD_NEVER_LOG', 'replacement_text': 'x'}})
    assert response.status_code == 409
    path = tmp_path / 'backend/runtime/telemetry/trajectories.jsonl'
    assert path.exists(), 'Real API/tool execution must create correlated trajectory evidence'
    events = [json.loads(line) for line in path.read_text().splitlines()]
    trace_id = response.headers['X-Forge-Request-ID']
    selected = [event for event in events if event['trace_id'] == trace_id]
    assert any(event['stage'] == 'approval' and event['status'] == 'denied' for event in selected)
    assert any(event['stage'] == 'request' and event['status'] == 'failed' for event in selected)
    assert 'PASSWORD_NEVER_LOG' not in path.read_text()
    assert 'sensitive-source.txt' not in path.read_text()


def test_generation_metrics_cover_continuation_without_exposing_text(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, 'PROJECT_ROOT', tmp_path)
    from app.inference import generate_completion
    from app.telemetry import record_inference
    from app.observability import trace_run
    calls = []
    def handler(request):
        if request.url.path == '/props':
            return httpx.Response(200, json={'default_generation_settings': {'n_ctx': 4096}})
        if request.url.path == '/apply-template':
            return httpx.Response(200, json={'prompt': 'fixture'})
        if request.url.path == '/tokenize':
            return httpx.Response(200, json={'tokens': [1]})
        calls.append(request)
        return httpx.Response(200, json={'model': 'test-model', 'choices': [{'message': {'content': 'PRIVATE_TEXT'},
            'finish_reason': 'length' if len(calls) == 1 else 'stop'}],
            'usage': {'prompt_tokens': 3, 'completion_tokens': 2},
            'timings': {'prompt_ms': 5, 'predicted_ms': 10, 'predicted_n': 2}})
    async def run():
        with trace_run('diagnostic'):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                result = await generate_completion(client, 'http://local', {
                    'messages': [{'role': 'user', 'content': 'USER_NEVER_LOG'}], 'max_tokens': 16, 'stream': False}, 'test-model')
                record_inference('chat', 'test-model', result['usage'], 10, 'completed')
    asyncio.run(run())
    record = json.loads((tmp_path / 'backend/runtime/telemetry/inference.jsonl').read_text().splitlines()[-1])
    assert record['timing']['round_count'] == 2
    assert record['timing']['prefill_ms'] == 10
    assert record['timing']['decode_ms'] == 20
    assert record['timing']['tokens_per_second'] == 200
    assert record['timing']['ttft_ms'] is None  # Non-streamed completion cannot prove first-token arrival.
    assert record['trace_id']
    assert 'PRIVATE_TEXT' not in (tmp_path / 'backend/runtime/telemetry/trajectories.jsonl').read_text()


@pytest.mark.parametrize('phase', ['start', 'stop'])
def test_monitor_failure_cannot_fail_generation(monkeypatch, phase):
    from app import inference
    class BrokenMonitor:
        def __init__(self, **kwargs): pass
        def start(self):
            if phase == 'start': raise OSError('private monitor detail')
        def stop(self): raise OSError('private monitor detail')
    monkeypatch.setattr(inference, 'ResourceMonitor', BrokenMonitor)
    async def fake_events(*args):
        yield {'type': 'done', 'answer': 'OK', 'model': 'fixture', 'usage': {}}
    monkeypatch.setattr(inference, '_generation_events', fake_events)
    result = asyncio.run(inference.generate_completion(None, '', {
        'messages': [], 'stream': False, 'max_tokens': 1}, 'fixture'))
    assert result['choices'][0]['message']['content'] == 'OK'


@pytest.mark.parametrize('stream', [False, True])
def test_failed_continuation_keeps_known_usage_and_manifest(tmp_path, monkeypatch, stream):
    from app import llm_client
    from app.schemas import ChatRequest
    monkeypatch.setattr(sandbox, 'PROJECT_ROOT', tmp_path)
    original = httpx.AsyncClient
    def handler(request):
        if request.url.path == '/props': return httpx.Response(200, json={'default_generation_settings': {'n_ctx': 4096}})
        if request.url.path == '/apply-template': return httpx.Response(200, json={'prompt': 'fixture'})
        if request.url.path == '/tokenize': return httpx.Response(200, json={'tokens': [1]})
        data = {'choices': [{'message': {'content': 'part'}, 'delta': {'content': 'part'}, 'finish_reason': 'length'}],
                'usage': {'prompt_tokens': 3, 'completion_tokens': 2}}
        if stream: return httpx.Response(200, text='data: ' + json.dumps(data) + '\n\ndata: [DONE]\n\n')
        return httpx.Response(200, json=data)
    monkeypatch.setattr(llm_client.httpx, 'AsyncClient', lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    async def run():
        with pytest.raises(llm_client.LLMUnavailableError):
            if stream: _ = [event async for event in llm_client.stream_chat(ChatRequest(message='fixture'))]
            else: await llm_client.complete_chat(ChatRequest(message='fixture'))
    asyncio.run(run())
    rows = [json.loads(line) for line in (tmp_path / 'backend/runtime/telemetry/inference.jsonl').read_text().splitlines()]
    assert len(rows) == 1
    assert rows[0]['status'] == 'failed'
    assert (rows[0]['prompt_tokens'], rows[0]['completion_tokens']) == (12, 8)
    assert rows[0]['manifest_id'] and rows[0]['timing']['round_count'] == 4


def test_interrupted_stream_keeps_server_reported_counts(tmp_path, monkeypatch):
    from app import llm_client
    from app.schemas import ChatRequest
    monkeypatch.setattr(sandbox, 'PROJECT_ROOT', tmp_path)
    original = httpx.AsyncClient
    class Interrupted(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"choices":[],"usage":{"prompt_tokens":3,"completion_tokens":2}}\n\n'
            raise httpx.ReadError('private transport detail')
    def handler(request):
        if request.url.path == '/props': return httpx.Response(200, json={'default_generation_settings': {'n_ctx': 4096}})
        if request.url.path == '/apply-template': return httpx.Response(200, json={'prompt': 'fixture'})
        if request.url.path == '/tokenize': return httpx.Response(200, json={'tokens': [1]})
        return httpx.Response(200, stream=Interrupted())
    monkeypatch.setattr(llm_client.httpx, 'AsyncClient', lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    async def run():
        with pytest.raises(llm_client.LLMUnavailableError):
            _ = [event async for event in llm_client.stream_chat(ChatRequest(message='fixture'))]
    asyncio.run(run())
    row = json.loads((tmp_path / 'backend/runtime/telemetry/inference.jsonl').read_text().splitlines()[-1])
    assert (row['prompt_tokens'], row['completion_tokens']) == (3, 2)
    assert row['usage_complete'] is False and row['status'] == 'failed'


def test_failed_provenance_cannot_fail_inference_reporting(monkeypatch):
    from app import telemetry
    def broken(**kwargs): raise OSError('private filesystem detail')
    monkeypatch.setattr(telemetry, 'build_experiment_manifest', broken)
    telemetry.record_inference('chat', 'fixture', {}, 1, 'completed')


def test_task_usage_is_kept_when_inference_log_is_unwritable(monkeypatch):
    from app import telemetry
    from app.observability import trace_run
    def unavailable(): raise OSError('private location')
    monkeypatch.setattr(telemetry, '_metrics_path', unavailable)
    with trace_run('diagnostic') as state:
        telemetry.record_inference('chat', 'fixture', {'prompt_tokens': 3, 'completion_tokens': 2}, 1, 'failed',
            timing_info={'usage_complete': False})
        assert state['usage'] == {'input_tokens': 3, 'output_tokens': 2}
        assert state['usage_complete'] is False
        assert len(state['manifest_ids']) == 1


def test_inference_cost_rejects_partial_gpu_energy(tmp_path, monkeypatch):
    from app import telemetry
    monkeypatch.setattr(sandbox, 'PROJECT_ROOT', tmp_path)
    monkeypatch.setenv('FORGE_COST_CONFIG', '{"currency":"MAD","electricity_per_kwh":1}')
    energy = {'kwh': 0.01, 'complete': False, 'coverage': [{'uuid': 'fixture', 'fraction': 0.01, 'seconds': 1}],
              'scope': 'GPU only', 'missing_devices': [], 'missing_intervals': [{'uuid': 'fixture', 'seconds': 99}]}
    telemetry.record_inference('chat', 'fixture', {}, 100000, 'completed',
        timing_info={'resources': {'energy': energy}})
    row = json.loads((tmp_path / 'backend/runtime/telemetry/inference.jsonl').read_text().splitlines()[-1])
    assert row['cost']['available'] is False and row['cost']['total'] is None
    assert row['cost']['subtotal'] == 0.01
    assert 'energy_coverage' in row['cost']['missing_inputs']
