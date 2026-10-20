// @vitest-environment happy-dom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ConnectorPanel } from './ConnectorPanel';

let host: HTMLDivElement;
let root: Root;
const selected: [] = [];
beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  host = document.createElement('div'); document.body.appendChild(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); vi.unstubAllGlobals(); });
async function render(conversationId: string) {
  const props = { conversationId, selected, onChange: vi.fn() };
  await act(async () => root.render(<ConnectorPanel {...props} />));
}
async function enterPath(value: string) {
  const input = host.querySelector('input')!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
}
async function read() {
  const button = Array.from(host.querySelectorAll('button')).find(item => item.textContent === 'Read preview')!;
  await act(async () => button.click());
}

it('removes private previews and source forms when switching conversations', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ result: { rows: [{ title: 'CHAT_A_PRIVATE' }] } }))));
  await render('A'); await enterPath('guide.md'); await read();
  expect(host.querySelector('pre')?.textContent).toContain('CHAT_A_PRIVATE');
  await render('B');
  expect(host.querySelector('pre')).toBeNull();
  expect(host.querySelector('input')!.value).toBe('');
});

it('does not display a late read after switching conversation or source', async () => {
  let finish!: (response: Response) => void;
  vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(resolve => { finish = resolve; })));
  await render('A'); await enterPath('guide.md'); await read();
  await render('B');
  await act(async () => finish(new Response(JSON.stringify({ result: { content: 'OLD_READ_PRIVATE' } }))));
  expect(host.querySelector('pre')).toBeNull();
  await enterPath('other.md'); await read();
  await act(async () => {
    const select = host.querySelector('select')!; select.value = 'github.read'; select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await act(async () => finish(new Response(JSON.stringify({ result: { content: 'OLD_SOURCE_PRIVATE' } }))));
  expect(host.querySelector('pre')).toBeNull();
});
