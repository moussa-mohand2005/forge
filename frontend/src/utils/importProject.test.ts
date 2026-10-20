import { describe, expect, it } from 'vitest';
import { buildImportedProject } from './importProject';

describe('buildImportedProject', () => {
  it('accepts an empty folder as a valid project', () => {
    expect(buildImportedProject('new-project', [])).toEqual({
      project: 'new-project',
      files: [],
      selectedFile: '',
      code: '// Empty workspace. Create your first file to get started.',
    });
  });
});
