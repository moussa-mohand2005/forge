"""Budget with the running llama-server's template and tokenizer, never chars/4."""
from app.model_output import LLMUnavailableError
from app.observability import set_server_props


async def check_budget(client, base_url: str, payload: dict) -> dict:
    try:
        response = await client.get(f'{base_url}/props')
        response.raise_for_status()
        props = response.json()
        capacity = props['default_generation_settings']['n_ctx']
        set_server_props(props)
        if type(capacity) is not int or capacity <= 0:
            raise ValueError('Invalid server context capacity')
        desired = payload['max_tokens']
        while True:
            template = {'messages': payload['messages'], 'add_generation_prompt': True}
            if payload.get('continue_final_message'):
                template['continue_final_message'] = True
                template['add_generation_prompt'] = False
            response = await client.post(f'{base_url}/apply-template', json=template)
            response.raise_for_status()
            prompt = response.json()['prompt']
            if not isinstance(prompt, str) or not prompt:
                raise ValueError('Missing formatted prompt')
            response = await client.post(f'{base_url}/tokenize', json={'content': prompt, 'add_special': True, 'parse_special': True})
            response.raise_for_status()
            tokens = response.json()['tokens']
            if not isinstance(tokens, list) or any(type(token) is not int for token in tokens):
                raise ValueError('Invalid tokenizer result')
            available = capacity - len(tokens) - 32
            # Drop only older turns, never the current question/source or partial reply.
            current_user = max((index for index, message in enumerate(payload['messages']) if message['role'] == 'user'), default=1)
            if available < desired and current_user > 1:
                del payload['messages'][1:current_user]
                continue
            break
        if available < min(256, desired):
            raise LLMUnavailableError(
                f'Context too large: {len(tokens)} input tokens leave only {max(0, available)} output tokens '
                f'in server context {capacity}. Choose a smaller file/context or increase llama-server context. '
                'The selected source and generated response were not truncated.'
                , code='context_too_large', status_code=503
            )
        payload['max_tokens'] = min(desired, available)
        return dict(capacity=capacity, input_tokens=len(tokens), answer_tokens=payload['max_tokens'], margin=32)
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise LLMUnavailableError('Cannot verify the server token budget; generation was not started.') from error
