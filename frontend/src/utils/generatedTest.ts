export function generatedTestRunner(testPath: string): 'pytest' | 'npm' {
  return testPath.toLowerCase().endsWith('.py') ? 'pytest' : 'npm';
}

export function generatedTestDefaults(filePath: string) {
  const parent = filePath.includes('/') ? filePath.slice(0, filePath.lastIndexOf('/') + 1) : '';
  const runner = generatedTestRunner(filePath);
  return { testPath: parent + (runner === 'pytest' ? 'test_generated.py' : 'generated.test.ts'), runner };
}

export function coverageFromOutput(output: string): string | null {
  const pytestTotal = output.match(/^TOTAL\s+.+?\s+(\d+(?:\.\d+)?%)\s*$/m);
  if (pytestTotal) return `Total coverage: ${pytestTotal[1]}`;
  const vitestTotal = output.match(/^\s*All files\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)/m);
  if (vitestTotal) return `Statements ${vitestTotal[1]}% · Branches ${vitestTotal[2]}% · Functions ${vitestTotal[3]}% · Lines ${vitestTotal[4]}%`;
  return null;
}
