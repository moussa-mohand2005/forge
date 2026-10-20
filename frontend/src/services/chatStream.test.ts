import { afterEach, expect, it, vi } from 'vitest';
import { readChatStream } from './chatStream';
import { sendSavedChatStream } from './workspaceApi';

afterEach(() => vi.unstubAllGlobals());

it('delivers Unicode deltas before completion across arbitrary byte boundaries', async () => {
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start(value) { controller = value; } });
  const onDelta = vi.fn();
  const result = readChatStream<{ answer: string }>(new Response(body), onDelta);
  const bytes = new TextEncoder().encode('data: {"type":"delta","content":"مرحبا"}\r\n\r\n');
  for (const byte of bytes) controller.enqueue(new Uint8Array([byte]));
  await vi.waitFor(() => expect(onDelta).toHaveBeenCalledWith('مرحبا'));
  controller.enqueue(new TextEncoder().encode('data: {"type":"done","answer":"مرحبا"}\n\n'));
  controller.close();
  await expect(result).resolves.toMatchObject({ answer: 'مرحبا' });
});

it('keeps delivered text and reports a stream error instead of success', async () => {
  const onDelta = vi.fn();
  const response = new Response('data: {"type":"delta","content":"Partial"}\n\ndata: {"type":"error","code":"token_limit","detail":"Output limit"}\n\n');
  await expect(readChatStream(response, onDelta)).rejects.toMatchObject({ code: 'token_limit' });
  expect(onDelta).toHaveBeenCalledWith('Partial');
});

it('rejects a connection ending without a completion event', async () => {
  await expect(readChatStream(new Response('data: {"type":"delta","content":"Partial"}\n\n'), () => {}))
    .rejects.toMatchObject({ code: 'incomplete_response' });
});

it('surfaces regular HTTP errors before trying to read streaming data', async () => {
  await expect(readChatStream(new Response('{"code":"chat_busy","detail":"Busy"}', { status: 409 }), () => {}))
    .rejects.toMatchObject({ code: 'chat_busy', message: 'Busy' });
});

it('uses the saved chat stream and returns the persisted message identity', async () => {
  let sent: { url: string; body: Record<string, unknown> } | undefined;
  vi.stubGlobal('fetch', async (url: string, options: RequestInit) => {
    sent = { url, body: JSON.parse(options.body as string) };
    return new Response('data: {"type":"delta","content":"Hello"}\n\ndata: {"type":"done","message":{"id":"reply-id","seq":2,"role":"assistant","content":"Hello","payload":{}}}\n\n');
  });
  const onDelta = vi.fn();
  await expect(sendSavedChatStream('conversation-id', { message: 'Hi' }, 'request-id', onDelta))
    .resolves.toEqual({ id: 'reply-id', seq: 2, role: 'assistant', content: 'Hello' });
  expect(onDelta).toHaveBeenCalledWith('Hello');
  expect(sent).toEqual({ url: 'http://127.0.0.1:8000/api/workspace/conversations/conversation-id/chat/stream', body: { message: 'Hi', request_id: 'request-id' } });
});
