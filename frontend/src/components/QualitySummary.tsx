import type {QualityScanResult} from '../types';

type Measurements = {
  technical_debt_proxy?: {
    standards_violations: number | null;
    blocks_above_complexity_10: number | null;
    measurement_incomplete: boolean;
  };
  duplication?: {percentage: number; duplicate_lines: number};
};

export function QualitySummary({result, onNavigate}: {result: QualityScanResult; onNavigate?: (path: string, line: number) => void}) {
  const metrics = result.metrics as Measurements | undefined;
  const debt = metrics?.technical_debt_proxy;
  const value = (n: number | null | undefined) => n == null ? 'unavailable' : String(n);
  return <div className="workflow-output">
    <p><span>[quality]</span> {result.files_scanned} files · {result.findings.length} findings · {result.duration_ms} ms</p>
    <p><span>[severity]</span> high={result.summary.high || 0}, medium={result.summary.medium || 0}, low={result.summary.low || 0}</p>
    {debt && <p><span>[measurements]</span> standards={value(debt.standards_violations)} · CC&gt;10={value(debt.blocks_above_complexity_10)} · duplicate lines={value(metrics?.duplication?.duplicate_lines)} · {value(metrics?.duplication?.percentage)}%</p>}
    {(debt?.measurement_incomplete || result.scan_limited || result.skipped_files?.length > 0) && <p><span>[scope]</span> Partial measurements — inspect missing tools, skipped files and scan limits.</p>}
    {debt && <p><span>[limits]</span> Static indicators, not accuracy, proven vulnerabilities or estimated repair hours. Python and JS/TS maintainability formulas differ.</p>}
    {result.findings.map((finding, index) => <p key={`${finding.path}-${finding.line}-${index}`}><span>[{finding.severity} · static]</span> {onNavigate && finding.line ? <button type="button" onClick={() => onNavigate(finding.path, finding.line!)}>{finding.path}:{finding.line}</button> : `${finding.path}${finding.line ? `:${finding.line}` : ''}`} — {finding.title}<small> {finding.detail} Suggested: {finding.suggestion}</small></p>)}
    {result.skipped_files.length > 0 && <details><summary>{result.skipped_files.length} skipped files</summary>{result.skipped_files.map(file => <p key={file.path}>{file.path}: {file.reason}</p>)}</details>}
    {result.metrics && <details><summary>Source metrics, selected rules and tool versions</summary><pre>{JSON.stringify(result.metrics, null, 2)}</pre></details>}
  </div>;
}
