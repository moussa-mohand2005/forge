import { useState } from 'react';
import { updateConversation, type Conversation } from '../services/workspaceApi';

export function ConversationList({ rows, selected, onSelect, onChanged }: {
  rows: Conversation[]; selected: string; onSelect: (id: string) => void; onChanged: () => void;
}) {
  const [query, setQuery] = useState('');
  const [archived, setArchived] = useState(false);
  const [editing, setEditing] = useState('');
  const [title, setTitle] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const change = async (id: string, values: { title?: string; pinned?: boolean; archived?: boolean }) => {
    setBusy(true); setError('');
    try { await updateConversation(id, values); setEditing(''); onChanged(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  };
  const visible = rows.filter(row => Boolean(row.archived) === archived && row.title.toLocaleLowerCase().includes(query.toLocaleLowerCase()));
  return <div className="conversation-manager">
    <input aria-label="Search conversations" placeholder="Search conversations…" dir="auto" value={query} onChange={event => setQuery(event.target.value)} />
    <label><input type="checkbox" checked={archived} onChange={event => setArchived(event.target.checked)} />Archived</label>
    {visible.map(row => <div key={row.id} className="conversation-row">
      <button className={row.id === selected ? 'conversation-item active' : 'conversation-item'} onClick={() => onSelect(row.id)} dir="auto">{row.pinned ? '★ ' : ''}{row.title}</button>
      {editing === row.id ? <form onSubmit={event => { event.preventDefault(); void change(row.id, { title: title.trim() }); }}>
        <input autoFocus aria-label="Conversation title" maxLength={160} dir="auto" value={title} onChange={event => setTitle(event.target.value)} />
        <button disabled={busy || !title.trim()}>Save</button><button type="button" onClick={() => setEditing('')}>Cancel</button>
      </form> : <div className="conversation-actions">
        <button disabled={busy} onClick={() => { setEditing(row.id); setTitle(row.title); }}>Rename</button>
        <button disabled={busy} onClick={() => void change(row.id, { pinned: !row.pinned })}>{row.pinned ? 'Unpin' : 'Pin'}</button>
        <button disabled={busy} onClick={() => void change(row.id, { archived: !row.archived })}>{row.archived ? 'Restore' : 'Archive'}</button>
      </div>}
    </div>)}
    {!visible.length && <p>No conversations found.</p>}
    {error && <p role="alert">{error}</p>}
  </div>;
}
