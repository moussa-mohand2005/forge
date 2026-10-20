import { describe, expect, it } from 'vitest';
import { collectContext, isContextPath } from './projectContext';

describe('project context', () => {
  it('includes relative types, runner configuration and a related test', async () => {
    const content: Record<string, string> = {
      'src/types.ts': 'export type Task = { id: string };',
      'package.json': '{"devDependencies":{"vitest":"1"}}',
      'vitest.config.ts': 'export default {};',
      'src/tasks.test.ts': "import { test } from 'vitest';",
      'src/unrelated.ts': 'unrelated',
    };
    const result = await collectContext('src/tasks.ts', "import type { Task } from './types';", Object.keys(content), async p => content[p]);
    expect(result.files.map(f => f.path)).toEqual(['src/types.ts', 'package.json', 'vitest.config.ts', 'src/tasks.test.ts']);
    expect(result.files[0].content).toContain('id: string');
  });

  it.each(['.env', '.env.local', 'src/../.env', '/etc/passwd', 'C:/keys.ts', '.git/config', 'id_rsa', 'secret.pem', 'node_modules/a.ts'])('excludes unsafe path %s', path => {
    expect(isContextPath(path)).toBe(false);
  });

  it('does not read secret imports and reports unresolved dependencies', async () => {
    const read: string[] = [];
    const result = await collectContext('src/main.ts', "import x from '../.env'; import y from './missing';", ['.env'], async p => { read.push(p); return 'secret'; });
    expect(read).toEqual([]);
    expect(result.omitted.length).toBe(2);
  });

  it('omits whole oversized files rather than silently truncating', async () => {
    const result = await collectContext('src/main.ts', "import './types';", ['src/types.ts'], async () => 'x'.repeat(50001));
    expect(result.files).toEqual([]);
    expect(result.omitted).toContain('src/types.ts: size limit');
  });

  it('detects cycles without duplicating the selected file', async () => {
    const result = await collectContext('src/a.ts', "import './b';", ['src/a.ts', 'src/b.ts'], async () => "import './a';");
    expect(result.files.map(f => f.path)).toEqual(['src/b.ts']);
  });
});

describe('bounded import resolution', () => {
  async function collect(selected: string, code: string, content: Record<string, string>) {
    const reads: string[] = [];
    const result = await collectContext(selected, code, Object.keys(content), async path => {
      reads.push(path);
      if (!(path in content)) throw new Error('unlisted read');
      return content[path];
    });
    return { ...result, reads };
  }

  it('uses the effective child baseUrl for inherited path mappings', async () => {
    const result = await collect('web/main.ts', "import '@lib/a';", {
      'tsconfig.json': '{"compilerOptions":{"baseUrl":".","paths":{"@lib/*":["lib/*"]}}}',
      'web/tsconfig.json': '{"extends":"../tsconfig.json","compilerOptions":{"baseUrl":"."}}',
      'lib/a.ts': 'wrong root', 'web/lib/a.ts': 'correct child',
    });
    expect(result.files.find(file => file.imported_by?.includes('web/main.ts'))?.path).toBe('web/lib/a.ts');
    expect(result.reads).not.toContain('lib/a.ts');
  });

  it('does not turn absolute Python imports into package-local imports', async () => {
    const result = await collect('pkg/main.py', 'import helpers', {
      'pkg/__init__.py': '', 'pkg/helpers.py': 'wrong relative module',
      'helpers.py': 'correct absolute module',
    });
    expect(result.files.map(file => file.path)).toEqual(['helpers.py']);
    expect(result.reads).not.toContain('pkg/helpers.py');
  });

  it('prefers a Python package to a same-named module', async () => {
    const result = await collect('main.py', 'import pkg', {
      'pkg.py': 'wrong module', 'pkg/__init__.py': 'correct package',
    });
    expect(result.files.map(file => file.path)).toEqual(['pkg/__init__.py']);
    expect(result.reads).not.toContain('pkg.py');
  });

  it('reserves file slots for direct imports before expanding transitives', async () => {
    const children = Object.fromEntries(Array.from({ length: 11 }, (_, i) => [`child${i}.ts`, '']));
    const result = await collect('main.ts', "import './a'; import './z-direct';", {
      'a.ts': Object.keys(children).map(path => `import './${path}';`).join('\n'),
      'z-direct.ts': 'direct evidence', ...children,
    });
    expect(result.files.slice(0, 2).map(file => file.path)).toEqual(['a.ts', 'z-direct.ts']);
    expect(result.files).toHaveLength(12);
  });

  it('reserves character budget for direct imports before expanding transitives', async () => {
    const result = await collect('main.ts', "import './a'; import './z-direct';", {
      'a.ts': "import './child';" + ' '.repeat(39900),
      'child.ts': 'x'.repeat(50000), 'z-direct.ts': 'z'.repeat(20000),
    });
    expect(result.files.map(file => file.path)).toEqual(['a.ts', 'z-direct.ts']);
    expect(result.omitted).toContain('child.ts: size limit');
  });

  it('resolves Python modules, child imports, aliases and package initializers under src', async () => {
    const result = await collect('src/main.py', 'import pkg.mod as x\nfrom pkg import child', {
      'src/pkg/__init__.py': '', 'src/pkg/mod.py': '', 'src/pkg/child.py': '',
    });
    expect(result.files.map(f => f.path)).toEqual(['src/pkg/__init__.py', 'src/pkg/mod.py', 'src/pkg/child.py']);
    expect(result.files.every(f => f.imported_by?.includes('src/main.py'))).toBe(true);
  });

  it('resolves Python relative symbols, dot-only imports and parent packages', async () => {
    const result = await collect('app/sub/main.py', 'from .helpers import f\nfrom . import helper\nfrom ..common import thing', {
      'app/sub/helpers.py': 'def f(): pass', 'app/sub/helper.py': '',
      'app/common.py': '', 'app/__init__.py': '', 'app/sub/__init__.py': '',
    });
    expect(result.files.map(f => f.path)).toEqual(expect.arrayContaining([
      'app/sub/helpers.py', 'app/sub/helper.py', 'app/common.py',
    ]));
    expect(result.omitted).toEqual([]);
  });

  it('records all importer edges through transitive imports and cycles', async () => {
    const result = await collect('main.ts', "import './a'; import './b';", {
      'a.ts': "import './b';", 'b.ts': "import './a';",
    });
    expect(result.files.find(f => f.path === 'a.ts')?.imported_by).toEqual(['main.ts', 'b.ts']);
    expect(result.files.find(f => f.path === 'b.ts')?.imported_by).toEqual(['main.ts', 'a.ts']);
    expect(result.reads).toEqual(['a.ts', 'b.ts']);
  });

  it('resolves nearest JSONC aliases, exact mappings, fallback targets and baseUrl', async () => {
    const result = await collect('web/src/main.ts', "import '@lib/x'; import 'exact'; import 'plain';", {
      'tsconfig.json': '{"compilerOptions":{"paths":{"@lib/*":["wrong/*"]}}}',
      'web/tsconfig.json': '{/* comment */"compilerOptions":{"baseUrl":".","paths":{"@lib/*":["missing/*","lib/*"],"exact":["lib/exact.ts"],},},}',
      'web/lib/x/index.ts': '', 'web/lib/exact.ts': '', 'web/plain.ts': '',
    });
    expect(result.files.slice(0, 3).map(f => f.path)).toEqual(['web/lib/x/index.ts', 'web/lib/exact.ts', 'web/plain.ts']);
    expect(result.files[0].imported_by).toEqual(['web/src/main.ts']);
    expect(result.reads.filter(p => p === 'web/tsconfig.json')).toHaveLength(1);
  });

  it('inherits local configs with targets relative to their declaring config', async () => {
    const result = await collect('web/main.ts', "import '@lib/a';", {
      'web/tsconfig.json': '{"extends":"../config/base"}',
      'config/base.json': '{"compilerOptions":{"paths":{"@lib/*":["../shared/*"]}}}',
      'shared/a.ts': '',
    });
    expect(result.files[0].path).toBe('shared/a.ts');
    expect(result.reads.filter(p => p === 'config/base.json')).toHaveLength(1);
  });

  it('reports unresolved external packages without guessing suffix matches', async () => {
    const result = await collect('main.ts', "import 'external';", { 'src/external.ts': '' });
    expect(result.files).toEqual([]);
    expect(result.omitted.some(s => s.includes('external'))).toBe(true);
  });

  it('reports config errors and refuses unsafe targets and extends without reading them', async () => {
    const result = await collect('main.ts', "import 'secret'; import 'missing';", {
      'tsconfig.json': '{"extends":"../outside","compilerOptions":{"paths":{"secret":[".env"]}}}',
      '.env': 'secret', '../outside.json': '{}',
    });
    expect(result.reads).toEqual(['tsconfig.json']);
    expect(result.omitted.some(s => s.includes('extends'))).toBe(true);
    expect(result.omitted.some(s => s.includes('secret'))).toBe(true);
  });

  it('bounds and caches config cycles while retaining usable local mappings', async () => {
    const result = await collect('main.ts', "import '@a'; import '@a';", {
      'tsconfig.json': '{"extends":"./base.json","compilerOptions":{"paths":{"@a":["a"]}}}',
      'base.json': '{"extends":"./tsconfig.json"}', 'a.ts': '',
    });
    expect(result.files[0].path).toBe('a.ts');
    expect(result.reads).toEqual(['tsconfig.json', 'base.json', 'a.ts']);
    expect(result.omitted.some(s => s.includes('cycle'))).toBe(true);
  });

  it('rejects escaping Python relatives and does not execute dynamic imports', async () => {
    const result = await collect('main.py', "from .. import outside\nimportlib.import_module('dynamic')", {
      'outside.py': '', 'dynamic.py': '',
    });
    expect(result.reads).toEqual([]);
    expect(result.omitted.some(s => s.includes('outside'))).toBe(true);
  });

  it('keeps dependency depth, whole-file size, total size and file count bounded', async () => {
    const chain = await collect('main.ts', "import './a';", {
      'a.ts': "import './b';", 'b.ts': "import './c';", 'c.ts': "import './d';", 'd.ts': '',
    });
    expect(chain.reads).toEqual(['a.ts', 'b.ts', 'c.ts']);
    const many = Object.fromEntries(Array.from({ length: 20 }, (_, i) => [`f${i}.ts`, 'x'.repeat(10000)]));
    const large = await collect('main.ts', Object.keys(many).map(p => `import './${p}';`).join('\n'), many);
    expect(large.files).toHaveLength(10);
    expect(large.files.reduce((n, f) => n + f.content.length, 0)).toBe(100000);
    const small = await collect('main.ts', Object.keys(many).map(p => `import './${p}';`).join('\n'), Object.fromEntries(Object.keys(many).map(p => [p, ''])));
    expect(small.files).toHaveLength(12);
  });

  it('expands a dependency reached later through a shorter route without rereading', async () => {
    const result = await collect('main.ts', "import './a'; import './c';", {
      'a.ts': "import './b';", 'b.ts': "import './c';", 'c.ts': "import './d';", 'd.ts': '',
    });
    expect(result.files.map(f => f.path)).toEqual(['a.ts', 'c.ts', 'b.ts', 'd.ts']);
    expect(result.reads).toEqual(['a.ts', 'c.ts', 'b.ts', 'd.ts']);
    expect(result.files.find(f => f.path === 'c.ts')?.imported_by).toEqual(['main.ts', 'b.ts']);
  });

  it('does not resolve paths against a fallback directory when baseUrl escapes the project', async () => {
    const result = await collect('main.ts', "import '@a';", {
      'tsconfig.json': '{"compilerOptions":{"baseUrl":"../outside","paths":{"@a":["a"]}}}',
      'a.ts': '',
    });
    expect(result.reads).toEqual(['tsconfig.json']);
    expect(result.omitted.some(s => s.includes('@a'))).toBe(true);
  });

  it('reports malformed configs while preserving relative dependency resolution', async () => {
    const result = await collect('main.ts', "import '@bad'; import './ok';", {
      'jsconfig.json': '{ /* broken', 'ok.ts': '',
    });
    expect(result.files[0].path).toBe('ok.ts');
    expect(result.omitted.some(s => s.includes('invalid JSONC'))).toBe(true);
    expect(result.reads.filter(p => p === 'jsconfig.json')).toHaveLength(1);
  });

  it('bounds config extends chains and all callback reads', async () => {
    const content: Record<string, string> = {
      'tsconfig.json': '{"extends":"./c0.json"}',
    };
    for (let i = 0; i < 30; i++) content[`c${i}.json`] = `{"extends":"./c${i + 1}.json"}`;
    const result = await collect('main.ts', "import '@missing';", content);
    expect(result.reads).toEqual(['tsconfig.json', 'c0.json', 'c1.json', 'c2.json']);
    expect(result.omitted.some(s => s.includes('config limit'))).toBe(true);
  });

  it('counts prefetched configs against the total size budget', async () => {
    const result = await collect('main.ts', "import '@a'; import './b';", {
      'tsconfig.json': '{"compilerOptions":{"paths":{"@a":["a"]}}}' + ' '.repeat(49000),
      'a.ts': 'x'.repeat(50000), 'b.ts': 'x'.repeat(2000),
    });
    expect(result.files.map(f => f.path)).toEqual(['a.ts', 'tsconfig.json']);
    expect(result.omitted).toContain('b.ts: size limit');
  });

  it('ignores Python imports inside docstrings and reports dynamic imports as unsupported', async () => {
    const result = await collect('main.py', '"""Example:\nimport phantom\n"""\nimportlib.import_module("dynamic")\n__import__("other")', {
      'phantom.py': '', 'dynamic.py': '', 'other.py': '',
    });
    expect(result.reads).toEqual([]);
    expect(result.omitted.some(s => s.includes('dynamic') && s.includes('unsupported'))).toBe(true);
  });

  it('resolves parenthesized Python child lists with inline comments', async () => {
    const result = await collect('main.py', 'from pkg import (\n first, # first child\n second,\n)', {
      'pkg/__init__.py': '', 'pkg/first.py': '', 'pkg/second.py': '',
    });
    expect(result.files.map(f => f.path)).toEqual(['pkg/__init__.py', 'pkg/first.py', 'pkg/second.py']);
  });

  it('caps callback attempts even when every source file is oversized', async () => {
    const content = Object.fromEntries(Array.from({ length: 40 }, (_, i) => [`f${i}.ts`, 'x'.repeat(50001)]));
    const result = await collect('main.ts', Object.keys(content).map(p => `import './${p}';`).join('\n'), content);
    expect(result.files).toEqual([]);
    expect(result.reads).toHaveLength(24);
    expect(result.omitted.some(s => s.includes('read limit'))).toBe(true);
  });
});
