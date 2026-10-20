import { useEffect, useState } from 'react';
import { ChevronDown, ChevronRight, Folder } from 'lucide-react';
import { getDirectory, type Tree } from '../services/workspaceApi';

type Props = { projectId: string; selected: string; onOpen: (path: string) => void; path?: string; depth?: number };

export function DirectoryExplorer({ projectId, selected, onOpen, path = '', depth = 0 }: Props) {
  const [rows, setRows] = useState<Tree['entries']>([]);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [pages, setPages] = useState(1);
  const [more, setMore] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      try {
        const entries: Tree['entries'] = [];
        let cursor: string | null = '';
        for (let page = 0; page < pages && cursor !== null; page++) {
          const result = await getDirectory(projectId, path, cursor);
          if (cancelled) return;
          entries.push(...result.entries); cursor = result.next_cursor;
        }
        setRows(current => JSON.stringify(current) === JSON.stringify(entries) ? current : entries);
        setMore(cursor !== null); setError('');
      } catch (reason) { if (!cancelled) setError(String(reason)); }
      finally { if (!cancelled) { setLoading(false); timer = setTimeout(refresh, 2000); } }
    };
    void refresh();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [projectId, path, pages]);
  return <div role={depth === 0 ? 'tree' : 'group'} aria-label={depth === 0 ? 'Project files' : undefined}>
    {rows.map(row => row.kind === 'directory' ? <div key={row.path}>
      <button className="folder-node" style={{ paddingLeft: 12 + depth * 16 }} aria-expanded={expanded.has(row.path)} onClick={() => setExpanded(current => { const next = new Set(current); if (next.has(row.path)) next.delete(row.path); else next.add(row.path); return next; })}>
        {expanded.has(row.path) ? <ChevronDown size={13} /> : <ChevronRight size={13} />}<Folder size={14} /><span dir="auto">{row.path.split('/').pop()}</span>
      </button>
      {expanded.has(row.path) && <DirectoryExplorer projectId={projectId} selected={selected} onOpen={onOpen} path={row.path} depth={depth + 1} />}
    </div> : <button key={row.path} className={selected === row.path ? 'selected file-node' : 'file-node'} title={row.path} style={{ paddingLeft: 16 + depth * 16 }} onClick={() => onOpen(row.path)}><span className="file-type">{row.path.split('.').pop()?.slice(0, 5)}</span><span dir="auto">{row.path.split('/').pop()}</span></button>)}
    {loading && <small>Loading…</small>}
    {!loading && !rows.length && !error && <small style={{ paddingLeft: 16 + depth * 16 }}>Empty folder</small>}
    {more && <button onClick={() => setPages(count => count + 1)}>Load more files</button>}
    {error && <small role="status">{error}</small>}
  </div>;
}
