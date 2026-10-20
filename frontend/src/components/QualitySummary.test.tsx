import {describe, expect, it} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {QualitySummary} from './QualitySummary';
import type {QualityScanResult} from '../types';

describe('quality measurements output', () => {
  it('shows unavailable measurements explicitly rather than zero', () => {
    const result: QualityScanResult = {
      status: 'completed', workspace_path: '.', files_scanned: 1, findings: [], summary: {},
      duration_ms: 1, mutating: false, skipped_files: [], scan_limited: false,
      metrics: {technical_debt_proxy: {standards_violations: null, blocks_above_complexity_10: null,
        measurement_incomplete: true}, duplication: {percentage: 0, duplicate_lines: 0}, files: []},
    };
    const html = renderToStaticMarkup(<QualitySummary result={result} />);
    expect(html).toContain('standards=unavailable');
    expect(html).toContain('CC&gt;10=unavailable');
    expect(html).toContain('Partial measurements');
  });
});
