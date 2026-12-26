import { afterEach, expect, it, vi } from 'vitest';
import { getDirectory, importProject } from './workspaceApi';

afterEach(() => vi.unstubAllGlobals());

it('requests a directory page without losing punctuation in paths or cursors', async () => {
  const page = { entries: [], next_cursor: null };
  const fetch = vi.fn().mockResolvedValue(Response.json(page));
  vi.stubGlobal('fetch', fetch);
  await expect(getDirectory('id', 'src/a & b', 'a+#')).resolves.toEqual(page);
  const url = new URL(fetch.mock.calls[0][0]);
  expect(url.pathname).toBe('/api/workspace/projects/id/directory');
  expect(url.searchParams.get('path')).toBe('src/a & b');
  expect(url.searchParams.get('after')).toBe('a+#');
});

it('preserves relative paths when importing files with the same name', async () => {
  const files = ['app/src/index.ts', 'app/test/index.ts'].map(path =>
    Object.defineProperty(new File(['export {}'], 'index.ts'), 'webkitRelativePath', { value: path }));
  const fetch = vi.fn().mockResolvedValue(Response.json({ id: 'new', name: 'app' }));
  vi.stubGlobal('fetch', fetch);
  await expect(importProject(files)).resolves.toMatchObject({ id: 'new' });
  const body: FormData = fetch.mock.calls[0][1].body;
  expect(body.get('project_name')).toBe('app');
  expect(body.getAll('files').map(file => (file as File).name)).toEqual(files.map(file => file.webkitRelativePath));
});

it('reports a rejected folder import instead of opening a partial project', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ detail: 'Invalid path' }, { status: 400 })));
  await expect(importProject([new File([''], 'index.ts')])).rejects.toThrow('Invalid path');
});
