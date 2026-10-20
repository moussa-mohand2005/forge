/** Static, best-effort resolution only. No compiler, configuration or source execution. */
export function resolvePath(directory: string, target: string): string | undefined {
  if (/^[\\/]|[:\\\x00-\x1f]/.test(target)) return;
  const parts = directory ? directory.split('/') : [];
  for (const part of target.split('/')) {
    if (!part || part === '.') continue;
    if (part === '..') { if (!parts.length) return; parts.pop(); }
    else parts.push(part);
  }
  return parts.join('/');
}

const directory = (path: string) => path.split('/').slice(0, -1).join('/');
const join = (a: string, b: string) => a ? `${a}/${b}` : b;

function jsFile(base: string, available: Set<string>): string | undefined {
  const stem = base.replace(/\.[cm]?js$/, '');
  return [base, ...['.ts', '.tsx', '.js', '.jsx', '.d.ts', '/index.ts', '/index.tsx', '/index.js', '.mts', '.cts', '.mjs', '.cjs', '/index.jsx', '/index.mjs', '/index.cjs'].map(ext => stem + ext)]
    .find(path => available.has(path));
}

// Strip comments and trailing commas only outside JSON strings (URLs remain intact).
function parseJsonc(text: string): unknown {
  let clean = '', quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      clean += c;
      if (c === '\\') clean += text[++i] ?? '';
      else if (c === '"') quoted = false;
    } else if (c === '"') { quoted = true; clean += c; }
    else if (c === '/' && text[i + 1] === '/') {
      while (i < text.length && text[i] !== '\n') i++;
      clean += '\n';
    } else if (c === '/' && text[i + 1] === '*') {
      const end = text.indexOf('*/', i + 2);
      if (end < 0) throw new Error('Unclosed comment');
      i = end + 1; clean += ' ';
    } else clean += c;
  }
  let json = ''; quoted = false;
  for (let i = 0; i < clean.length; i++) {
    const c = clean[i];
    if (quoted) {
      json += c;
      if (c === '\\') json += clean[++i] ?? '';
      else if (c === '"') quoted = false;
    } else if (c === '"') { quoted = true; json += c; }
    else if (c !== ',' || !/^\s*[}\]]/.test(clean.slice(i + 1))) json += c;
  }
  return JSON.parse(json.replace(/^\uFEFF/, ''));
}

type Config = { baseUrl?: string; pathsOrigin?: string; paths: Record<string, string[]> };
const object = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value);

function pythonStatements(code: string): string {
  let result = '';
  for (let i = 0; i < code.length; i++) {
    const c = code[i];
    if (c === '#') {
      while (i < code.length && code[i] !== '\n') i++;
      result += '\n';
    } else if (c === '"' || c === "'") {
      const delimiter = code.slice(i, i + 3) === c.repeat(3) ? c.repeat(3) : c;
      i += delimiter.length;
      result += ' ';
      while (i < code.length && code.slice(i, i + delimiter.length) !== delimiter) {
        if (code[i] === '\n') result += '\n';
        if (code[i] === '\\') i++;
        i++;
      }
      i += delimiter.length - 1;
    } else result += c;
  }
  return result;
}

export function createImportResolver(
  available: Set<string>, read: (path: string) => Promise<string | undefined>, omitted: string[],
) {
  const configs = new Map<string, Config>();
  let configCount = 0;
  const loadConfig = async (path: string, chain: string[] = []): Promise<Config> => {
    const empty = (): Config => ({ paths: Object.create(null) as Record<string, string[]> });
    if (chain.includes(path)) { omitted.push(`${path}: config extends cycle`); return empty(); }
    const cached = configs.get(path);
    if (cached) return cached;
    if (chain.length >= 4 || configCount >= 8) { omitted.push(`${path}: config limit`); return empty(); }
    configCount++;
    let result = empty();
    const text = await read(path);
    if (text !== undefined) {
      try {
        const config = parseJsonc(text);
        if (!object(config)) throw new Error('Expected object');
        if (config.extends !== undefined) {
          const parent = typeof config.extends === 'string' && config.extends.startsWith('.')
            ? resolvePath(directory(path), config.extends) : undefined;
          const candidate = parent === undefined ? undefined : [parent, parent + '.json'].find(p => available.has(p));
          if (candidate) result = await loadConfig(candidate, [...chain, path]);
          else omitted.push(`${path}: unresolved or excluded config extends`);
        }
        result = { ...result, paths: { ...result.paths } };
        if (config.compilerOptions !== undefined && !object(config.compilerOptions)) throw new Error('Invalid compilerOptions');
        const options = config.compilerOptions ?? {};
        if (object(options)) {
          if (options.baseUrl !== undefined) {
            if (typeof options.baseUrl !== 'string') throw new Error('Invalid baseUrl');
            result.baseUrl = resolvePath(directory(path), options.baseUrl);
            if (result.baseUrl === undefined) throw new Error('Excluded baseUrl');
          }
          if (options.paths !== undefined) {
            if (!object(options.paths)) throw new Error('Invalid paths');
            // Preserve raw targets: a child's effective baseUrl can override the parent's.
            result.paths = Object.create(null) as Record<string, string[]>;
            result.pathsOrigin = directory(path);
            for (const [key, targets] of Object.entries(options.paths)) {
              if ((key.match(/\*/g)?.length ?? 0) > 1 || !Array.isArray(targets) || !targets.every(t => typeof t === 'string' && (t.match(/\*/g)?.length ?? 0) <= 1)) {
                omitted.push(`${path}: unsupported paths mapping ${key}`); continue;
              }
              result.paths[key] = targets;
            }
          }
        }
      } catch { omitted.push(`${path}: invalid JSONC configuration`); result = empty(); }
    }
    configs.set(path, result);
    return result;
  };
  const nearestConfig = (path: string): string | undefined => {
    const parts = directory(path).split('/').filter(Boolean);
    for (let i = parts.length; i >= 0; i--) {
      for (const name of ['tsconfig.json', 'jsconfig.json']) {
        const candidate = join(parts.slice(0, i).join('/'), name);
        if (available.has(candidate)) return candidate;
      }
    }
  };

  const javascript = async (path: string, code: string): Promise<string[]> => {
    const files: string[] = [];
    for (const match of code.matchAll(/(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*)['"]([^'"]+)['"]/g)) {
      const specifier = match[1];
      let resolved: string | undefined;
      if (specifier.startsWith('.')) {
        const base = resolvePath(directory(path), specifier);
        resolved = base === undefined ? undefined : jsFile(base, available);
      } else {
        const configPath = nearestConfig(path);
        if (configPath) {
          const config = await loadConfig(configPath);
          const keys = Object.keys(config.paths).filter(key => {
            const star = key.indexOf('*');
            return star < 0 ? key === specifier : specifier.startsWith(key.slice(0, star)) && specifier.endsWith(key.slice(star + 1)) && specifier.length >= key.length - 1;
          }).sort((a, b) => Number(b === specifier) - Number(a === specifier) || b.split('*')[0].length - a.split('*')[0].length || b.length - a.length);
          if (keys.length) {
            const key = keys[0], star = key.indexOf('*');
            const capture = star < 0 ? '' : specifier.slice(star, specifier.length - (key.length - star - 1));
            for (const target of config.paths[key]) {
              // Apply the effective config base only after inheritance and capture substitution.
              const base = resolvePath(config.baseUrl ?? config.pathsOrigin ?? directory(configPath), target.replace('*', capture));
              resolved = base === undefined ? undefined : jsFile(base, available);
              if (resolved) break;
            }
          } else if (config.baseUrl !== undefined) {
            const base = resolvePath(config.baseUrl, specifier);
            resolved = base === undefined ? undefined : jsFile(base, available);
          }
        }
      }
      if (resolved) files.push(resolved);
      else omitted.push(`${specifier}: unresolved or excluded import`);
    }
    return files;
  };

  const python = (path: string, code: string): string[] => {
    const files: string[] = [];
    const statements = pythonStatements(code);
    if (/(?:\b__import__|\bimportlib\.import_module)\s*\(/.test(statements)) {
      omitted.push(`${path}: unsupported dynamic Python import`);
    }
    const parts = directory(path).split('/').filter(Boolean);
    const roots: string[] = [];
    const packageRoot = [...parts];
    let packaged = false;
    while (packageRoot.length && available.has(join(packageRoot.join('/'), '__init__.py'))) {
      packaged = true;
      packageRoot.pop();
    }
    if (packaged) roots.push(packageRoot.join('/'));
    else if (parts[0] === 'src') roots.push('src');
    for (let i = parts.length; i >= 0; i--) {
      const root = parts.slice(0, i).join('/');
      if (available.has(join(root, 'pyproject.toml'))) roots.push(root, join(root, 'src'));
    }
    roots.push('', 'src');
    const moduleFiles = (base: string): string[] => {
      const module = [join(base, '__init__.py'), base + '.py'].find(p => available.has(p));
      if (!module) return [];
      const segments = base.split('/');
      const initializers = segments.slice(0, -1).flatMap((_, i) => {
        const init = segments.slice(0, i + 1).join('/') + '/__init__.py';
        return available.has(init) ? [init] : [];
      });
      return [...initializers, module];
    };
    // Common static statements, including comma lists and parenthesized from-imports.
    for (const match of statements.matchAll(/^[ \t]*(?:from[ \t]+([.\w]+)[ \t]+import[ \t]+(\([^)]*\)|[^\r\n;#]+)|import[ \t]+([^\r\n;#]+))/gm)) {
      const from = match[1];
      const names = (match[2] ?? match[3]).replace(/[()]/g, '').split(',').map(s => s.trim().split(/\s+as\s+/)[0]).filter(Boolean);
      for (const name of from ? [''] : names) {
        const module = from ?? name;
        if (!/^(?:\.*[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|\.+)$/.test(module)) continue;
        const dots = module.match(/^\.+/)?.[0].length ?? 0;
        const tail = module.slice(dots).replace(/\./g, '/');
        const bases = dots
          ? (dots > parts.length ? [] : [join(parts.slice(0, parts.length - dots + 1).join('/'), tail)].map(p => p.replace(/\/$/, '')))
          : [...new Set(roots)].map(root => join(root, tail));
        let resolved: string[] = [];
        for (const base of bases) {
          const parent = moduleFiles(base);
          const children = from ? names.flatMap(child => /^[A-Za-z_]\w*$/.test(child) ? moduleFiles(join(base, child)) : []) : [];
          if (parent.length || children.length) { resolved = [...parent, ...children]; break; }
        }
        if (resolved.length) files.push(...new Set(resolved));
        else omitted.push(`${module}${from ? ' import ' + names.join(', ') : ''}: unresolved or excluded Python import`);
      }
    }
    return files;
  };
  return (path: string, code: string): Promise<string[]> => /\.pyi?$/.test(path)
    ? Promise.resolve(python(path, code)) : javascript(path, code);
}
