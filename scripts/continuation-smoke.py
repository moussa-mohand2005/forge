"""Verify automatic continuation against an already-running local model."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app import llm_client
from app.schemas import ChatRequest


async def run(base_url):
    llm_client.LLAMA_SERVER_URL = base_url
    events = []
    request = ChatRequest(message='Output exactly this sentence and nothing else: The quick brown fox jumps over the lazy dog.')
    async for event in llm_client.stream_chat(request, max_tokens=8):
        events.append(event)
    answer = events[-1]['answer']
    continuations = sum(event['type'] == 'continuation' for event in events)
    assert events[-1]['type'] == 'done', 'Model did not complete the response'
    assert continuations >= 1, 'The fixture did not exercise automatic continuation'
    assert 'The quick brown fox jumps over the lazy dog.' in answer, 'Continuation lost or repeated sentence content'
    assert ''.join(event['content'] for event in events if event['type'] == 'delta').strip() == answer
    print(json.dumps({'status': 'passed', 'continuations': continuations, 'answer': answer, 'usage': events[-1]['usage']}, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='http://127.0.0.1:8080')
    asyncio.run(run(parser.parse_args().base_url))
