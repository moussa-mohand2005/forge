import { describe, expect, it } from 'vitest';
import { buildFileTree } from './fileTree';

describe('buildFileTree', () => {
  it('nests files under their folder paths and sorts folders before files', () => {
    expect(buildFileTree(['src/App.tsx', 'README.md', 'src/utils/tasks.ts'])).toEqual([
      { kind: 'folder', name: 'src', path: 'src', children: [
        { kind: 'folder', name: 'utils', path: 'src/utils', children: [
          { kind: 'file', name: 'tasks.ts', path: 'src/utils/tasks.ts' },
        ] },
        { kind: 'file', name: 'App.tsx', path: 'src/App.tsx' },
      ] },
      { kind: 'file', name: 'README.md', path: 'README.md' },
    ]);
  });
});
