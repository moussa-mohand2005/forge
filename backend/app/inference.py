"""Bounded automatic continuation shared by chat, JSON tasks and agents."""
import json
import hashlib
import math
import time
from contextlib import aclosing

from app.model_adapters import ensure_explicit_lora
from app.model_output import LLMUnavailableError, complete_output
from app.token_budget import check_budget
from app.observability import trace_run, trace_event, set_generation_metrics, current_trace_id
from app.resource_metrics import ResourceMonitor
from app.security import redact_sensitive_text
import os


MAX_GENERATION_ROUNDS = 4
MAX_COMPLETION_TOKENS = 8192
MAX_OUTPUT_CHARACTERS = 100000


def usage_counts(value):
    if not isinstance(value, dict):
        raise ValueError('Invalid usage')
    counts = {name: value.get(name, 0) for name in ('prompt_tokens', 'completion_tokens')}
    if any(type(count) is not int or count < 0 for count in counts.values()):
        raise ValueError('Invalid usage counts')
    return counts


def _server_timing(data):
    timings = data.get('timings') if isinstance(data, dict) else None
    if not isinstance(timings, dict): return {}
    return {key: float(timings[key]) for key in ('prompt_ms', 'predicted_ms', 'predicted_n')
            if type(timings.get(key)) in (int, float) and math.isfinite(timings[key]) and timings[key] >= 0}


async def generation_events(client, base_url, payload, default_model):
    ensure_explicit_lora(payload)
    configured_pid = os.getenv('FORGE_MODEL_SERVER_PID', '')
    monitor = None
    try:
        monitor = ResourceMonitor(pid=int(configured_pid) if configured_pid.isdecimal() and int(configured_pid) > 0 else None)
        monitor.start()
    except Exception:
        monitor = None
    measurement = {'started': time.perf_counter(), 'rounds': [], 'first_content_at': None,
                   'stream': bool(payload.get('stream')), 'settings': {key: payload[key] for key in (
                       'temperature', 'max_tokens', 'stream', 'top_p', 'top_k', 'seed', 'lora') if key in payload},
                   'prompt_sha256': hashlib.sha256(json.dumps([message['content'] for message in payload['messages']
                       if message.get('role') == 'system'], ensure_ascii=False).encode()).hexdigest()}
    with trace_run('inference') as state:
        measurement['trace_id'] = current_trace_id()
        completed = False
        try:
            async with aclosing(_generation_events(client, base_url, payload, default_model, measurement)) as events:
                async for event in events:
                    if event['type'] == 'done': completed = True
                    yield event
        except BaseException as error:
            if not completed:
                state['status'] = 'cancelled' if isinstance(error, GeneratorExit) or type(error).__name__ == 'CancelledError' else 'failed'
            elif isinstance(error, GeneratorExit):
                return
            raise
        finally:
            rounds = measurement['rounds']
            resources = {'available': False, 'reason': 'resource_sampling_failed'}
            if monitor is not None:
                try: resources = monitor.stop()
                except Exception: pass
            known_usage = {key: sum(row.get('usage', {}).get(key, 0) for row in rounds)
                           for key in ('prompt_tokens', 'completion_tokens')}
            measured_prefill = all('prompt_ms' in row['server'] for row in rounds) and bool(rounds)
            measured_decode = all('predicted_ms' in row['server'] and 'predicted_n' in row['server'] for row in rounds) and bool(rounds)
            decode = sum(row['server'].get('predicted_ms', 0) for row in rounds) if measured_decode else None
            timing = {'trace_id': measurement['trace_id'], 'round_count': len(rounds), 'rounds': rounds,
                'request_ms': round((time.perf_counter()-measurement['started'])*1000, 3),
                'ttft_ms': round((measurement['first_content_at']-measurement['started'])*1000, 3) if measurement['first_content_at'] is not None else None,
                'ttft_scope': 'first_nonempty_model_stream_content_including_budget_and_transport' if measurement['stream'] else 'unavailable_nonstream',
                'prefill_ms': sum(row['server']['prompt_ms'] for row in rounds) if measured_prefill else None,
                'prefill_source': 'server_timings' if measured_prefill else 'unavailable_server_did_not_report',
                'decode_ms': decode,
                'tokens_per_second': round(sum(row['server']['predicted_n'] for row in rounds)*1000/decode, 4) if decode and decode > 0 else None,
                'tokens_per_second_scope': 'server_predicted_tokens_over_decode_time' if measured_decode else 'unavailable_server_did_not_report',
                'budget_ms': round(sum(row.get('budget_ms', 0) for row in rounds), 3),
                'status': state['status'], 'settings': measurement['settings'], 'prompt_sha256': measurement['prompt_sha256'],
                'resources': resources, 'known_usage': known_usage,
                'usage_complete': completed and all(row.get('usage_reported') for row in rounds),
                'usage_scope': 'server_reported_counts_only; unknown_or_unfinished_rounds_not_estimated'}
            set_generation_metrics(timing)
            trace_event('inference', 'completed' if state['status'] == 'completed' else 'failed', details={
                key: timing.get(key) for key in ('request_ms', 'ttft_ms', 'prefill_ms', 'decode_ms', 'tokens_per_second', 'prompt_sha256')})


async def _generation_events(client, base_url, payload, default_model, measurement):
    original_messages = [{**message, 'content': redact_sensitive_text(message['content'])} for message in payload['messages']]
    payload['messages'] = [dict(message) for message in original_messages]
    requested_budget = payload['max_tokens']
    answer = ''
    model = default_model
    total_usage = {'prompt_tokens': 0, 'completion_tokens': 0}
    spent = 0
    for round_index in range(MAX_GENERATION_ROUNDS):
        row = {'round': round_index + 1, 'server': {}, 'stream_first_content_ms': None, 'finish_reason': None}
        measurement['rounds'].append(row)
        remaining = MAX_COMPLETION_TOKENS - spent
        if remaining <= 0:
            break
        payload['max_tokens'] = min(requested_budget, remaining)
        if round_index:
            payload['messages'] = original_messages + [{'role': 'assistant', 'content': answer}]
            payload['continue_final_message'] = True
            payload['add_generation_prompt'] = False
        budget_start = time.perf_counter()
        await check_budget(client, base_url, payload)
        row['budget_ms'] = round((time.perf_counter()-budget_start)*1000, 3)
        # Retain any history compaction applied by the budget check for later rounds.
        original_messages = [dict(message) for message in (payload['messages'][:-1] if round_index else payload['messages'])]
        round_text = ''
        round_usage = {}
        finish = None
        generation_start = time.perf_counter()
        if payload.get('stream'):
            async with client.stream('POST', f'{base_url}/v1/chat/completions', json=payload) as response:
                if response.is_error:
                    await response.aread()
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith('data:'):
                        continue
                    data = line[5:].strip()
                    if data == '[DONE]':
                        break
                    chunk = json.loads(data)
                    row['server'].update(_server_timing(chunk))
                    model = chunk.get('model') or model
                    if chunk.get('usage') is not None:
                        round_usage = chunk['usage']
                        row['usage'] = usage_counts(round_usage)
                        row['usage_reported'] = all(key in round_usage for key in ('prompt_tokens', 'completion_tokens'))
                    choices = chunk.get('choices', [])
                    if not choices:
                        continue
                    choice = choices[0]
                    content = choice.get('delta', {}).get('content')
                    if content is not None and not isinstance(content, str):
                        raise ValueError('Invalid stream content')
                    if content:
                        if row['stream_first_content_ms'] is None:
                            now = time.perf_counter()
                            row['stream_first_content_ms'] = round((now-generation_start)*1000, 3)
                            if measurement['first_content_at'] is None: measurement['first_content_at'] = now
                        round_text += content
                        if len(answer) + len(round_text) > MAX_OUTPUT_CHARACTERS:
                            raise LLMUnavailableError('The response reached the automatic continuation size limit.', code='continuation_limit')
                        yield {'type': 'delta', 'content': content}
                    if choice.get('finish_reason') is not None:
                        finish = choice['finish_reason']
        else:
            response = await client.post(f'{base_url}/v1/chat/completions', json=payload)
            response.raise_for_status()
            data = response.json()
            row['server'].update(_server_timing(data))
            model = data.get('model') or model
            choice = data['choices'][0]
            round_text = choice['message']['content']
            if not isinstance(round_text, str):
                raise ValueError('Invalid completion content')
            finish = choice.get('finish_reason')
            round_usage = data.get('usage', {})
        row['wall_ms'] = round((time.perf_counter()-generation_start)*1000, 3)
        row['finish_reason'] = finish if finish in {'stop', 'length', 'content_filter'} else None
        counts = usage_counts(round_usage)
        row['usage'] = counts
        row['usage_reported'] = all(key in round_usage for key in ('prompt_tokens', 'completion_tokens'))
        row['effective_completion_tokens_per_second'] = round(counts['completion_tokens']*1000/row['wall_ms'], 4) if row['wall_ms'] else None
        trace_event('generation.round', 'completed' if finish in {'stop', 'length'} else 'failed', duration_ms=row['wall_ms'], details={
            'round': row['round'], **counts, 'budget_ms': row['budget_ms'],
            'prefill_ms': row['server'].get('prompt_ms'), 'decode_ms': row['server'].get('predicted_ms')})
        for key in total_usage:
            total_usage[key] += counts[key]
        spent += round_usage.get('completion_tokens', payload['max_tokens'])
        if not round_text.strip():
            raise LLMUnavailableError('Qwen returned an empty continuation. The response is incomplete.', code='incomplete_response')
        answer += round_text
        if len(answer) > MAX_OUTPUT_CHARACTERS:
            raise LLMUnavailableError('The response reached the automatic continuation size limit.', code='continuation_limit')
        if finish != 'length':
            # Includes fail-closed handling for missing finish reasons/content filtering.
            content, metadata = complete_output({
                'choices': [{'finish_reason': finish, 'message': {'content': answer}}],
                'model': model, 'usage': total_usage,
            }, default_model)
            yield {'type': 'done', 'answer': content, **metadata}
            return
        if round_index + 1 < MAX_GENERATION_ROUNDS and spent < MAX_COMPLETION_TOKENS:
            yield {'type': 'continuation', 'round': round_index + 2}
    raise LLMUnavailableError(
        'The response is still incomplete after the automatic continuation limit. Request a smaller task.',
        code='continuation_limit',
    )


async def generate_completion(client, base_url, payload, default_model):
    try:
        async with aclosing(generation_events(client, base_url, payload, default_model)) as events:
            async for event in events:
                if event['type'] == 'done':
                    return {
                        'choices': [{'finish_reason': 'stop', 'message': {'content': event['answer']}}],
                        'model': event['model'], 'usage': event['usage'],
                    }
    except (KeyError, IndexError, AttributeError, TypeError, ValueError) as error:
        raise LLMUnavailableError('Qwen returned an unexpected response format. Please retry.') from error
    raise LLMUnavailableError('Qwen did not complete its response.', code='incomplete_response')
