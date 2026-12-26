import { confirmAction } from '../utils/confirmAction';
import { useEffect, useState } from 'react';
import { ChevronDown, ChevronRight, Database, FileText, RefreshCw, Trash2 } from 'lucide-react';
import type { Citation, KnowledgeScope, Retrieval } from '../types';
import { knowledge, type IndexInfo } from '../services/workspaceApi';
import './knowledge.css';

type Props = {
  project: string; files: string[]; current: string; revision: number;
  value: KnowledgeScope | null; change: (value: KnowledgeScope | null) => void;
};

export function KnowledgeBase({ project, files, current, revision, value, change }: Props) {
  const [open, setOpen] = useState(false);
  const [info, setInfo] = useState<IndexInfo>();
  const [filter, setFilter] = useState('');
  const [docs, setDocs] = useState(false);
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const [reload, setReload] = useState(0);
  const running = info?.stage === 'scanning' || info?.stage === 'embedding';
  const paths = value?.paths ?? [];
  const scope = value?.scope ?? 'off';
  useEffect(() => {
    if (!open && !running && !reload) return;
    let closed = false;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const result = await knowledge(project).status();
        if (closed) return;
        setInfo(result);
        if (['scanning', 'embedding'].includes(result.stage)) timer = setTimeout(load, 900);
      } catch (err) { if (!closed) setError(String(err)); }
    };
    void load();
    return () => { closed = true; clearTimeout(timer); };
  }, [project, open, running, revision, reload]);

  async function command(action: 'index' | 'rebuild' | 'clear') {
    if (action === 'clear' && !(await confirmAction('Clear this project index? Your files will stay on disk.', 'Clear index'))) return;
    setError('');
    setPending(true);
    try {
      const api = knowledge(project);
      if (action === 'clear') { await api.clear(); change(null); }
      else await api.index(action === 'rebuild');
      setReload(n => n + 1);
    } catch (err) { setError(String(err)); }
    finally { setPending(false); }
  }
  const matches = files.filter(p => (docs ? /\.(md|markdown|txt|rst)$/i : /\.(py|[jt]sx?|[mc]js|md|markdown|txt|rst|css|html)$/i).test(p)
    && p.toLowerCase().includes(filter.toLowerCase()));
  const state = running ? info.stage + ' · ' + info.processed : info?.stage === 'failed' ? 'Index failed'
    : info?.chunks ? (info.vectors === info.chunks ? 'Ready' : 'Partial') : 'Not indexed';
  return <section className="kb" aria-label="Knowledge Base">
    <div className="kb-top">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? <ChevronDown size={14}/> : <ChevronRight size={14}/>}<Database size={14}/>Knowledge Base
      </button>
      <select aria-label="Retrieval scope" value={scope} onChange={e => {
        const next = e.target.value as KnowledgeScope['scope'] | 'off';
        change(next === 'off' ? null : { scope: next, paths: next === 'files' ? paths : [] });
        setDocs(false); setFilter('');
        if (next === 'files' || (next === 'current' && !current)) setOpen(true);
      }}>
        <option value="off">Off</option><option value="current">Current file</option>
        <option value="files">Files ({paths.length})</option><option value="project">Project</option>
      </select>
    </div>
    {open && <div className="kb-details">
      {!info && !error && <div role="status">Loading index…</div>}
      {info && <>
        <div className="kb-state" role="status"><strong>{state}</strong><span>{info.files} files · {info.chunks} chunks</span></div>
        <div>{info.model.split('/').pop()} · {info.vectors} vectors</div>
        <div>Updated {info.updated_at ? new Date(info.updated_at).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' }) : '—'}</div>
      </>}
      <div className="kb-actions">
        <button disabled={pending || running} onClick={() => void command('index')}>Index</button>
        <button disabled={pending || running} onClick={() => void command('rebuild')}><RefreshCw size={12}/>Rebuild</button>
        <button disabled={pending || running} onClick={() => void command('clear')}><Trash2 size={12}/>Clear</button>
      </div>
      <button onClick={() => { setDocs(!docs); setFilter(''); change({ scope: 'files', paths }); }}>
        <FileText size={13}/>{docs && scope === 'files' ? 'Show all files' : 'Attach project docs'}
      </button>
      {scope === 'files' && <>
        <input aria-label="Filter project files" placeholder="Filter files…" value={filter} onChange={e => setFilter(e.target.value)}/>
        <div className="kb-list">{matches.map(path => <label key={path} title={path}>
          <input type="checkbox" checked={paths.includes(path)} disabled={!paths.includes(path) && paths.length >= 24}
            onChange={e => change({ scope: 'files', paths: e.target.checked ? [...paths, path] : paths.filter(p => p !== path) })}/>
          {path}</label>)}{!matches.length && 'No matching files'}</div>
      </>}
      <div>{scope === 'off' ? 'Choose a scope to use retrieval in chat and Run agent.' :
        scope === 'current' ? current || 'Open a file first.' : 'Search uses saved files. Excluded files are skipped.'}</div>
      {error && <div role="alert">{error}</div>}
    </div>}
  </section>;
}

export function SourceLinks({ data, navigate }: { data: Retrieval; navigate: (source: Citation) => void }) {
  return <div className="kb-sources">
    <strong>{data.mode === 'none' ? 'No matching context' : 'Sources · ' + data.mode.split('+').join(' + ')}</strong>
    {data.failed.length > 0 && <span>Unavailable · {data.failed.join(', ')}</span>}
    {data.sources.map(s => <button key={s.path + ':' + s.start_line} title={s.path} onClick={() => navigate(s)}>
      <FileText size={12}/>{s.path} · {s.start_line}–{s.end_line}
    </button>)}
  </div>;
}
