import { createImportResolver } from './importResolution';

export type ContextFile = { path: string; content: string; imported_by?: string[] };
export type ProjectContext = { files: ContextFile[]; omitted: string[] };

export function isContextPath(path: string): boolean {
  if (!path || path.startsWith('/') || /[:\\\x00-\x1f]/.test(path)) return false;
  const parts = path.split('/');
  if (parts.some(p => !p || p === '..' || p === '.')) return false;
  if (parts.some(p => /^(?:node_modules|dist|build|\.git|\.ssh|\.aws|\.venv|venv|__pycache__|\.env(?:\..*)?|id_rsa|id_ed25519)$/i.test(p))) return false;
  if (/\.(?:pem|key|p12|pfx)$/i.test(path)) return false;
  // Forge can safely inspect text files as context, not only source-code files.
  // Binary and archive formats remain excluded because the backend preview rejects them.
  return !/\.(?:exe|dll|bin|png|jpe?g|gif|webp|ico|pdf|zip|gz|7z|rar|mp4|mp3|woff2?|ttf)$/i.test(path);
}

/** Bounded source collection; these character limits are NOT a tokenizer budget. */
export async function collectContext(selected: string, code: string, paths: string[], read: (path: string) => Promise<string>): Promise<ProjectContext> {
  const result: ProjectContext = { files: [], omitted: [] };
  const available = new Set(paths.filter(isContextPath));
  if (!isContextPath(selected)) { result.omitted.push(`${selected}: unavailable or excluded`); return result; }
  const visited = new Set([selected]);
  const pending: { path: string; content: string; depth: number }[] = [];
  const cache = new Map<string, string | undefined>();
  let total = 0;
  let reads = 0;
  // Prefetched config text shares the character budget and cache with source reads.
  const boundedRead = async (path: string): Promise<string | undefined> => {
    if (cache.has(path)) return cache.get(path);
    cache.set(path, undefined);
    if (!isContextPath(path) || !available.has(path)) { result.omitted.push(`${path}: unavailable or excluded`); return; }
    if (reads >= 24) { result.omitted.push(`${path}: read limit`); return; }
    reads++;
    try {
      const content = await read(path);
      if (content.length > 50000 || total + content.length > 100000) { result.omitted.push(`${path}: size limit`); return; }
      if (content.includes('\0')) { result.omitted.push(`${path}: binary content`); return; }
      total += content.length;
      cache.set(path, content);
      return content;
    } catch { result.omitted.push(`${path}: unreadable`); }
  };
  const resolveImports = createImportResolver(available, boundedRead, result.omitted);
  const add = async (path: string, depth: number, importer?: string): Promise<void> => {
    const existing = result.files.find(file => file.path === path);
    if (existing && importer && isContextPath(importer)) {
      existing.imported_by ??= [];
      if (existing.imported_by.length < 12 && !existing.imported_by.includes(importer)) existing.imported_by.push(importer);
    }
    if (visited.has(path)) return;
    visited.add(path);
    if (result.files.length >= 12) { result.omitted.push(`${path}: file limit`); return; }
    const content = await boundedRead(path);
    if (content !== undefined) {
      result.files.push({ path, content, ...(importer ? { imported_by: [importer] } : {}) });
      if (depth < 2) pending.push({ path, content, depth });
    }
  };
  const dependencies = async (path: string, content: string, depth: number) => {
    for (const dependency of await resolveImports(path, content)) await add(dependency, depth, path);
  };
  await dependencies(selected, code, 0);
  // Breadth-first discovery reserves slots/characters for direct evidence first.
  while (pending.length) {
    const next = pending.shift()!;
    await dependencies(next.path, next.content, next.depth + 1);
  }
  const directories = selected.split('/').slice(0, -1);
  for (let depth = directories.length; depth >= 0; depth--) {
    const prefix = depth ? directories.slice(0, depth).join('/') + '/' : '';
    for (const name of ['package.json', 'vitest.config.ts', 'vitest.config.js', 'tsconfig.json', 'jsconfig.json', 'pyproject.toml', 'pytest.ini', 'conftest.py']) {
      if (available.has(prefix + name)) await add(prefix + name, 2);
    }
  }
  const stem = selected.replace(/\.[^.]+$/, '');
  for (const suffix of ['.test.ts', '.test.tsx', '.spec.ts', '.test.js', '.spec.js']) {
    if (available.has(stem + suffix)) await add(stem + suffix, 2);
  }
  return result;
}
