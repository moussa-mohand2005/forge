"""Checks for the development experiment's completeness scoring, not model quality."""
import importlib.util
import asyncio
import json
import os
from pathlib import Path

import pytest


def load_runner():
    path = Path(__file__).resolve().parents[2] / 'scripts/measure_section4.py'
    assert path.exists(), 'section4 experiment runner is missing'
    spec = importlib.util.spec_from_file_location('section4_measurements', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_sequence_requires_exact_complete_order_without_extra_prose():
    score = load_runner().sequence_quality
    assert score('1\n2\n3\n', 3)['complete'] is True
    for text in ('1\n2', '1\n2\n2\n3', '1\n3\n2', 'Here:\n1\n2\n3'):
        assert score(text, 3)['complete'] is False


def test_sequence_reports_missing_and_repeated_values():
    report = load_runner().sequence_quality('1\n2\n2\n4', 4)
    assert report['missing'] == [3]
    assert report['repeated'] == [2]


def test_context_variants_preserve_relevant_source_identically():
    runner = load_runner()
    case = {'question': 'value?', 'relevant_context': 'FEE = 7\n',
            'irrelevant_context_unit': '# unrelated\n', 'irrelevant_repetitions': 2}
    full, reduced = runner.context_variants(case)
    assert full.endswith(case['relevant_context'])
    assert reduced.endswith(case['relevant_context'])
    assert '# unrelated\n# unrelated\n' in full
    assert '# unrelated' not in reduced


def test_runtime_binding_uses_cli_endpoint_instead_of_stale_environment(monkeypatch):
    monkeypatch.setenv('LLAMA_SERVER_URL', 'http://127.0.0.1:8080')
    monkeypatch.setenv('FORGE_MODEL_SERVER_PID', '1')
    load_runner().configure_runtime('http://127.0.0.1:8084', 15860)
    assert os.environ['LLAMA_SERVER_URL'] == 'http://127.0.0.1:8084'
    assert os.environ['FORGE_MODEL_SERVER_PID'] == '15860'


def test_experiment_refuses_nonlocal_endpoints_before_sending_prompts():
    with pytest.raises(ValueError, match='loopback'):
        load_runner().configure_runtime('https://example.com', 10)


def test_concurrency_throughput_uses_wall_clock_not_sum_of_user_latencies():
    rows = [{'status': 'completed', 'usage_complete': True, 'usage': {'completion_tokens': 10}},
            {'status': 'completed', 'usage_complete': True, 'usage': {'completion_tokens': 10}}]
    result = load_runner().workload_summary(rows, 1000)
    assert result['output_tokens_per_second'] == 20
    assert result['completed'] == 2


def test_workload_failure_does_not_claim_complete_usage_or_success():
    rows = [{'status': 'completed', 'usage': {'completion_tokens': 10}},
            {'status': 'failed'}]
    result = load_runner().workload_summary(rows, 1000)
    assert result['output_tokens_per_second'] is None
    assert result['known_output_tokens'] == 10
    assert result['failed'] == 1


def test_queue_metrics_distinguish_missing_measurements_from_zero():
    parse = load_runner().queue_gauges
    assert parse('llamacpp:requests_processing 2\nllamacpp:requests_deferred 1\n') == {
        'processing': 2.0, 'deferred': 1.0}
    assert parse('# missing\n')['deferred'] is None
    assert parse('llamacpp:requests_deferred NaN\n')['deferred'] is None


def test_python_extraction_does_not_accept_prose_or_multiple_blocks():
    extract = load_runner().python_candidate
    code = 'def clamp(value, low, high):\n    return value\n'
    assert extract(code) == code
    assert extract('```python\n' + code + '```') == code
    assert extract('Explanation\n```python\n' + code + '```') is None
    assert extract('```python\n' + code + '```\n```python\nprint(1)\n```') is None


def test_successful_answer_with_incomplete_usage_has_no_numeric_throughput():
    row = {'status': 'completed', 'usage_complete': False, 'usage': {'completion_tokens': 0}}
    assert load_runner().workload_summary([row], 1000)['output_tokens_per_second'] is None


@pytest.mark.parametrize('rounds', [
    [('stop', None)],
    [('length', {'prompt_tokens': 6, 'completion_tokens': 2}), ('stop', None)],
    [('length', {'prompt_tokens': 6, 'completion_tokens': 2}), ('error', None)],
])
def test_measure_preserves_round_termination_and_known_partial_usage(monkeypatch, rounds):
    import httpx
    monkeypatch.delenv('FORGE_MODEL_SERVER_PID', raising=False)
    index = 0

    def handle(request):
        nonlocal index
        if request.url.path == '/props':
            return httpx.Response(200, json={'default_generation_settings': {'n_ctx': 4096}})
        if request.url.path == '/apply-template':
            return httpx.Response(200, json={'prompt': 'formatted'})
        if request.url.path == '/tokenize':
            return httpx.Response(200, json={'tokens': [1]})
        finish, usage = rounds[index]
        index += 1
        if finish == 'error':
            return httpx.Response(503, json={'error': 'busy'})
        chunk = {'choices': [{'delta': {'content': '1\n'}, 'finish_reason': finish}]}
        if usage is not None:
            chunk['usage'] = usage
        return httpx.Response(200, text='data: ' + json.dumps(chunk) + '\n\ndata: [DONE]\n\n')

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await load_runner().measure(client, 'http://127.0.0.1:8084', 'Count', 8)

    row = asyncio.run(run())
    assert row['usage_complete'] is False
    assert row['metrics']['rounds'][0]['finish_reason'] == rounds[0][0]
    assert row['known_usage']['completion_tokens'] == (2 if len(rounds) > 1 else 0)
    assert row['status'] == ('failed' if rounds[-1][0] == 'error' else 'completed')
