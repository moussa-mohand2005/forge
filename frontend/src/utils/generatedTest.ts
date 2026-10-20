export function generatedTestRunner(testPath: string): 'pytest' | 'npm' {
  return testPath.toLowerCase().endsWith('.py') ? 'pytest' : 'npm';
}

export function generatedTestDefaults(filePath: string) {
  const parent = filePath.includes('/') ? filePath.slice(0, filePath.lastIndexOf('/') + 1) : '';
  const runner = generatedTestRunner(filePath);
  return { testPath: parent + (runner === 'pytest' ? 'test_generated.py' : 'generated.test.ts'), runner };
}
