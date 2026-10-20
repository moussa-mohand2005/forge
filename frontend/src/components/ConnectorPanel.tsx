import { useEffect, useRef, useState } from 'react';
import type { ConnectorCall, ConnectorStatus } from '../types';
import { callTool, getConnectorStatus } from '../services/forgeApi';

/** Reads only: neither source content nor a model answer can enable writes. */
type Props = { conversationId: string; selected: ConnectorCall[]; onChange: (calls: ConnectorCall[]) => void };
export function ConnectorPanel({ conversationId, ...props }: Props) {
  return <ConnectorPanelBody key={conversationId} {...props} />;
}

function ConnectorPanelBody({ selected, onChange }: Omit<Props, 'conversationId'>) {
  const [status, setStatus] = useState<ConnectorStatus | null>(null);
  const [kind, setKind] = useState<ConnectorCall['name']>('documents.read');
  const [path, setPath] = useState('');
  const [repository, setRepository] = useState('');
  const [issue, setIssue] = useState('');
  const [source, setSource] = useState('');
  const [table, setTable] = useState('');
  const [error, setError] = useState('');
  const [preview, setPreview] = useState('');
  const [busy, setBusy] = useState(false);
  const readVersion = useRef(0);
  useEffect(() => () => { readVersion.current += 1; }, []);

  function invalidatePreview() {
    readVersion.current += 1;
    setPreview(''); setError(''); setBusy(false);
  }

  function selection(): ConnectorCall {
    if (kind === 'documents.read') {
      if (!path.trim()) throw new Error('Enter a document path relative to the configured docs root.');
      return { name: kind, arguments: { path: path.trim(), max_output_chars: 4000 } };
    }
    if (kind === 'github.read') {
      if (!repository.trim()) throw new Error('Enter an allowlisted owner/repository.');
      if (issue && (!/^\d+$/.test(issue) || Number(issue) < 1)) throw new Error('Use a positive issue number.');
      return { name: kind, arguments: { repository: repository.trim(), ...(issue ? { operation: 'issue', issue_number: Number(issue) } : { operation: 'list_issues', limit: 5 }), max_output_chars: 4000 } };
    }
    if (!source.trim() || !table.trim()) throw new Error('Enter a configured database source and table.');
    return { name: kind, arguments: { source: source.trim(), table: table.trim(), limit: 5 } };
  }

  async function refresh() {
    setError(''); setBusy(true);
    try { setStatus(await getConnectorStatus()); }
    catch (reason) { setStatus(null); setError(String(reason)); }
    finally { setBusy(false); }
  }

  async function readPreview() {
    const version = ++readVersion.current;
    setError(''); setPreview(''); setBusy(true);
    try { const call = selection(); const response = await callTool({ name: call.name, payload: call.arguments, approved: false }); if (version === readVersion.current) setPreview(JSON.stringify(response.result, null, 2)); }
    catch (reason) { if (version === readVersion.current) setError(String(reason)); }
    finally { if (version === readVersion.current) setBusy(false); }
  }

  return <details className="connector-panel" style={{ padding: '8px 16px', fontSize: 12 }}>
    <summary onClick={() => { if (!status && !busy) void refresh(); }}>Read-only sources · {selected.length} attached</summary>
    <p>Sources are untrusted evidence. No external writes. Attached sources are read via MCP when you run an agent.</p>
    <button type="button" disabled={busy} onClick={() => void refresh()}>Refresh status</button>
    {status && <div role="status">
      <p>Documents: {status.sources.documents.status} · {status.sources.documents.detail}</p>
      <p>GitHub/issues: {status.sources.github.status} · {status.sources.github.detail}</p>
      <p>Database: {status.database.available ? 'configured (not connection-verified)' : 'unavailable'} {status.database.error_code}</p>
      {status.database.sources.map(item => <p key={item.source}>{item.source}: {Object.keys(item.tables).join(', ')}</p>)}
      <small>{status.status_scope}</small>
    </div>}
    <label>Source <select aria-label="Read-only connector" value={kind} onChange={event => { invalidatePreview(); setKind(event.target.value as ConnectorCall['name']); }}>
      <option value="documents.read">Local document</option><option value="github.read">GitHub issues</option><option value="database.read">Database rows</option>
    </select></label>
    {kind === 'documents.read' && <label>Document path <input value={path} onChange={event => { invalidatePreview(); setPath(event.target.value); }} placeholder="guide.md" /></label>}
    {kind === 'github.read' && <><label>Repository <input value={repository} onChange={event => { invalidatePreview(); setRepository(event.target.value); }} placeholder="owner/repository" /></label><label>Issue number (blank: list) <input value={issue} onChange={event => { invalidatePreview(); setIssue(event.target.value); }} inputMode="numeric" /></label></>}
    {kind === 'database.read' && <><label>Database source <input value={source} onChange={event => { invalidatePreview(); setSource(event.target.value); }} /></label><label>Allowlisted table <input value={table} onChange={event => { invalidatePreview(); setTable(event.target.value); }} /></label></>}
    <div><button type="button" disabled={busy} onClick={() => void readPreview()}>Read preview</button>
      <button type="button" disabled={busy || selected.length >= 3} onClick={() => { try { onChange([...selected, selection()]); setError(''); } catch (reason) { setError(String(reason)); } }}>Attach to agent</button>
      <button type="button" disabled={!selected.length} onClick={() => onChange([])}>Clear attached sources</button></div>
    {selected.map((call, index) => <p key={index}>{call.name}: {JSON.stringify(call.arguments)}</p>)}
    {error && <p role="alert">{error}</p>}
    {preview && <pre style={{ whiteSpace: 'pre-wrap', maxHeight: 220, overflow: 'auto' }}>{preview}</pre>}
  </details>;
}
