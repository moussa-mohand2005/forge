import {describe,it,expect} from 'vitest';
import {generatedTestDefaults, generatedTestRunner} from './generatedTest';

describe('generated test execution selection',()=>{
 it('selects a Python test in the existing source directory',()=>{
  expect(generatedTestDefaults('package/math.py')).toEqual({testPath:'package/test_generated.py',runner:'pytest'});
 });
 it('selects Vitest for TypeScript and respects the edited test extension',()=>{
  expect(generatedTestDefaults('src/math.ts')).toEqual({testPath:'src/generated.test.ts',runner:'npm'});
  expect(generatedTestRunner('tests/test_math.py')).toBe('pytest');
 });
});
