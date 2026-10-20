"""Offline, assistant-only loss formatting; never truncate or approve data."""
import hashlib
from pathlib import Path

from training.eligibility import eligible_for_training


def load_pinned_tokenizer(folder, expected_hashes):
    folder = Path(folder)
    if not expected_hashes:
        raise ValueError('Tokenizer hashes are required')
    actual = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
              for p in folder.iterdir() if p.is_file()}
    if actual != expected_hashes:
        raise ValueError('Tokenizer file hash inventory mismatch')
    from transformers import AutoTokenizer
    return AutoTokenizer.from_pretrained(folder, local_files_only=True, trust_remote_code=False)


def format_example(row, tokenizer, max_tokens=2048):
    if type(max_tokens) is not int or max_tokens <= 0:
        raise ValueError('Invalid token budget')
    if row.get('split') not in ('train', 'validation') or not eligible_for_training(row):
        raise ValueError('Only eligible Train/Validation rows may be formatted')
    messages = row.get('messages')
    if not isinstance(messages, list) or len(messages) != 3:
        raise ValueError('Expected system/user/assistant messages')
    clean = []
    for message, role in zip(messages, ('system', 'user', 'assistant')):
        if not isinstance(message, dict) or message.get('role') != role:
            raise ValueError('Unexpected role')
        if any(key in message for key in ('tool_calls', 'function_call', 'tool_call_id')):
            raise ValueError('Tool messages are unsupported')
        content = message.get('content')
        if not isinstance(content, str) or not content.strip():
            raise ValueError('Empty or invalid content')
        if any(marker in content for marker in tokenizer.all_special_tokens):
            raise ValueError('Literal special boundary in content')
        clean.append({'role': role, 'content': content})
    full = tokenizer.apply_chat_template(clean, tokenize=False, add_generation_prompt=False)
    prefix = tokenizer.apply_chat_template(clean[:2], tokenize=False, add_generation_prompt=True)
    if not full.startswith(prefix):
        raise ValueError('Chat template has no stable assistant prefix')
    encoded = tokenizer(full, add_special_tokens=False, return_offsets_mapping=True)
    ids = encoded['input_ids']
    if len(ids) > max_tokens or not ids:
        raise ValueError('Sequence exceeds token budget; truncation is forbidden')
    if 'token_count' in row and (type(row['token_count']) is not int or row['token_count'] != len(ids)):
        raise ValueError('Cached token count mismatch')
    boundary = len(prefix)
    labels = []
    for token, (start, end) in zip(ids, encoded['offset_mapping'], strict=True):
        if start < boundary < end and full[start:boundary].strip():
            raise ValueError('Token spans non-whitespace assistant header')
        labels.append(token if end > boundary else -100)
    if all(label == -100 for label in labels):
        raise ValueError('No supervised assistant tokens')
    return {'input_ids': ids, 'attention_mask': [1] * len(ids), 'labels': labels}


def collate_examples(examples, *, pad_token_id):
    import torch
    if not examples or type(pad_token_id) is not int or pad_token_id < 0:
        raise ValueError('Nonempty examples and a valid padding token required')
    for item in examples:
        if not item['input_ids'] or len({len(item[k]) for k in ('input_ids', 'labels', 'attention_mask')}) != 1:
            raise ValueError('Invalid example dimensions')
    width = max(len(item['input_ids']) for item in examples)
    return {key: torch.tensor([item[key] + [padding] * (width - len(item[key])) for item in examples],
                              dtype=torch.long)
            for key, padding in (('input_ids', pad_token_id), ('labels', -100), ('attention_mask', 0))}
