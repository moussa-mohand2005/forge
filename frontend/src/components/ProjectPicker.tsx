import { useEffect, useRef, useState, type ChangeEvent } from 'react';
import { browseFolders, importProject, openProject, pickFolder, type Folders, type Project } from '../services/workspaceApi';

export function ProjectPicker({ onOpen, onClose }: { onOpen: (project: Project) => void; onClose: () => void }) {
  const [folders, setFolders] = useState<Folders | null>(null);
  const [path, setPath] = useState('.');
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const generation = useRef(0);
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);
  const browse = async (value: string) => {
    const current = ++generation.current;
    setBusy(true); setError('');
    try {
      const result = await browseFolders(value);
      if (current === generation.current) { setFolders(result); setPath(result.path); }
    } catch (reason) { if (current === generation.current) setError(String(reason)); }
    finally { if (current === generation.current) setBusy(false); }
  };
  useEffect(() => { void browse('.'); return () => { generation.current++; }; }, []);
  const open = async (create: boolean) => {
    setBusy(true); setError('');
    try {
      if (create && (!name.trim() || /[\\/:]/.test(name) || ['.', '..'].includes(name.trim()))) throw new Error('Enter a folder name without slashes.');
      const value = create ? `${path.replace(/[\\/]$/, '')}/${name.trim()}` : path;
      onOpen(await openProject(value, create));
    } catch (reason) { setError(String(reason)); }
    finally { setBusy(false); }
  };
  const chooseNativeFolder = async () => {
    setBusy(true); setError('');
    try {
      const result = await pickFolder();
      await browse(result.path);
    } catch (reason) { setError(String(reason)); setBusy(false); }
  };
  const chooseBrowserFolder = async (event: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files || []);
    if (!files.length) return;
    setBusy(true); setError('');
    try { onOpen(await importProject(files)); }
    catch (reason) { setError(String(reason)); }
    finally { setBusy(false); event.target.value = ''; }
  };
  return <dialog ref={dialog} className="workspace-dialog" aria-label="Open project" onCancel={event => { event.preventDefault(); if (!busy) onClose(); }}>
    <header><h2>Open a project folder</h2><button disabled={busy} onClick={onClose}>Close</button></header>
    <div className="workspace-picker-actions"><label className="browser-folder-button">Import a copy…<input type="file" disabled={busy} multiple onChange={chooseBrowserFolder} {...({ webkitdirectory: 'true', directory: 'true' } as Record<string, string>)} /></label><button type="button" disabled={busy} onClick={() => void chooseNativeFolder()}>System folder picker…</button></div>
    <form onSubmit={event => { event.preventDefault(); void browse(path); }}><label>Folder path<input value={path} onChange={event => setPath(event.target.value)} /></label><button disabled={busy}>Browse</button></form>
    <div className="folder-picker-list">{folders?.parent && <button disabled={busy} onClick={() => void browse(folders.parent!)}>← Parent folder</button>}{folders?.folders.map(folder => <button key={folder.path} disabled={busy} onClick={() => void browse(folder.path)}>📁 {folder.name}</button>)}</div>
    <button disabled={busy} onClick={() => void open(false)}>Open this folder</button>
    <form onSubmit={event => { event.preventDefault(); void open(true); }}><label>New project folder<input placeholder="my-project" value={name} onChange={event => setName(event.target.value)} /></label><button disabled={busy || !name.trim()}>Create and open</button></form>
    {error && <p role="alert" className="chat-error">{error}</p>}
  </dialog>;
}
