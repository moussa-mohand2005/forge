export class ChatStreamError extends Error {
  constructor(message: string, readonly code: string) {
    super(message);
    this.name = 'ChatStreamError';
  }
}

/** Read SSE frames even when HTTP chunks split Arabic UTF-8 characters. */
export async function readChatStream<T>(response: Response, onDelta: (content: string) => void): Promise<T> {
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new ChatStreamError(error?.detail || 'Forge could not answer this request.', error?.code || 'request_failed');
  }
  if (!response.body) throw new ChatStreamError('Streaming is unavailable.', 'invalid_response');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      let boundary: RegExpExecArray | null;
      while ((boundary = /\r?\n\r?\n/.exec(buffer))) {
        const frame = buffer.slice(0, boundary.index);
        buffer = buffer.slice(boundary.index + boundary[0].length);
        const data = frame.split(/\r?\n/).filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart()).join('\n');
        if (!data) continue;
        const event = JSON.parse(data);
        if (event.type === 'error') throw new ChatStreamError(event.detail || 'The response was interrupted.', event.code || 'stream_failed');
        if (event.type === 'delta' && typeof event.content === 'string') onDelta(event.content);
        if (event.type === 'done') return event as T;
      }
      if (done) throw new ChatStreamError('The connection ended before the response completed. Please retry.', 'incomplete_response');
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export async function postChatStream<T>(url: string, body: unknown, onDelta: (content: string) => void): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  } catch {
    throw new ChatStreamError('Forge API is unavailable. Start the backend and retry.', 'api_unavailable');
  }
  return readChatStream<T>(response, onDelta);
}
