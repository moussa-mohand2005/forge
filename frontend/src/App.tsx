import { useEffect, useMemo, useRef, useState, type ReactNode, type CSSProperties } from 'react';
import { PanelResizeHandle, usePanelSize } from './components/PanelResizeHandle';
import { Bot, ChevronDown, ChevronRight, Files, FlaskConical, Folder, FolderOpen, Layers3, MessageSquare, Plus, Search, Settings2 } from 'lucide-react';
import { EditorWorkspace } from './EditorWorkspace';
import { ResearchResults } from './components/ResearchResults';
import { ConversationList } from './components/ConversationList';
import { DirectoryExplorer } from './components/DirectoryExplorer';
import { getFileStamp } from './services/workspaceApi';
import { buildFileTree, type FileTreeNode } from './utils/fileTree';
import { isContextPath } from './utils/projectContext';
import type { AgentId } from './types';
import { activateProject, createConversation, getFile, getTree, listConversations, listProjects, selectFile, pickFolder, openProject,
  watchProject, writeFile, importProject, getFilePreview, type Project, type Conversation, type Tree, type FileContent } from './services/workspaceApi';

export function App() {
  const [sidebarWidth, setSidebarWidth] = usePanelSize('left', 260);
  const [projects, setProjects] = useState<Project[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [tree, setTree] = useState<Tree>({ entries: [], truncated: false });
  const [selectedFile, setSelectedFile] = useState('');
  const [file, setFile] = useState<FileContent | null>(null);
  const [query, setQuery] = useState('');
  const [activeSection, setActiveSection] = useState<'explorer' | 'search' | 'chats' | 'agents' | 'research' | 'settings'>('explorer');
  const [requestedAgent, setRequestedAgent] = useState<AgentId | undefined>();
  const [error, setError] = useState('');
  const [connection, setConnection] = useState('Connecting');
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState('');
  const [entryKind, setEntryKind] = useState<'file' | 'directory' | null>(null);
  const [entryName, setEntryName] = useState('');
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const draftRef = useRef('');
  const fileRef = useRef<FileContent | null>(null);
  const saveInFlight = useRef<Promise<boolean> | null>(null);
  const [saveStatus, setSaveStatus] = useState('Saved');
  const [fileError, setFileError] = useState('');
  const [openedFiles, setOpenedFiles] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const currentProject = useRef('');
  const browserPickerRef = useRef<HTMLInputElement>(null);
  const choosingFolder = useRef(false);
  const chooseNativeProject = async () => {
    if (choosingFolder.current || busy) return;
    choosingFolder.current = true;
    try {
      if (!(await save())) return;
      setBusy(true); setError('');
      const selection = await pickFolder();
      const row = await openProject(selection.path);
      setProjects(current => [row, ...current.filter(item => item.id !== row.id)]);
      await chooseProject(row);
    } catch (reason) {
      if (!(reason instanceof Error && reason.message.includes('cancelled'))) setError(String(reason));
    } finally { choosingFolder.current = false; setBusy(false); }
  };
  const readSequence = useRef(0);
  const navigationSequence = useRef(0);
  const selectedRef = useRef('');
  const editingRef = useRef(false);
  const files = useMemo(() => tree.entries.filter(item => item.kind === 'file').map(item => item.path), [tree]);
  const paths = useMemo(() => tree.entries.filter(item => item.path.toLowerCase().includes(query.toLowerCase())).map(item => item.path + (item.kind === 'directory' ? '/' : '')), [tree, query]);
  const fileTree = useMemo(() => buildFileTree(paths), [paths]);

  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => { if (editingRef.current) { event.preventDefault(); event.returnValue = ''; } };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, []);

  const readSelected = async (id: string, path: string) => {
    const sequence = ++readSequence.current;
    setFileError('');
    if (!path) { setFile(null); fileRef.current = null; return; }
    try {
      const result = await getFilePreview(id, path);
      if (sequence === readSequence.current && id === currentProject.current && path === selectedRef.current && !editingRef.current) {
        fileRef.current = result; draftRef.current = result.content;
        setFile(result); setDraft(result.content); setSaveStatus('Saved'); setError('');
      }
    } catch (reason) {
      if (sequence === readSequence.current && id === currentProject.current) { setFile(null); fileRef.current = null; setFileError(String(reason)); }
    }
  };
  const refreshConversations = async (id: string) => {
    const rows = await listConversations(id);
    if (id === currentProject.current) setConversations(rows);
    return rows;
  };
  const chooseProject = async (value: Project) => {
    if (busy) return;
    const navigation = ++navigationSequence.current;
    if (!(await save())) return;
    if (navigation !== navigationSequence.current) return;
    currentProject.current = value.id;
    selectedRef.current = value.selected_file;
    editingRef.current = false;
    readSequence.current++;
    setEditing(false); setProject(value); setSelectedFile(value.selected_file); setFile(null);
    fileRef.current = null; setFileError(''); setOpenedFiles(value.selected_file ? [value.selected_file] : []);
    setTree({ entries: [], truncated: false }); setQuery(''); setConversationId(''); setConversations([]); setError('');
    setEntryKind(null);
    try {
      await activateProject(value.id);
      const [rows, recent] = await Promise.all([refreshConversations(value.id), listProjects()]);
      if (value.id !== currentProject.current) return;
      setProjects(recent);
      const savedConversation = window.localStorage.getItem(`forge:last-conversation:${value.id}`);
      const selectedConversation = rows.find(row => row.id === savedConversation && !row.archived) || rows.find(row => !row.archived);
      if (selectedConversation) {
        setConversationId(selectedConversation.id);
        window.localStorage.setItem(`forge:last-conversation:${value.id}`, selectedConversation.id);
      }
      else {
        const conversation = await createConversation(value.id);
        if (value.id === currentProject.current) {
          setConversations([conversation]);
          setConversationId(conversation.id);
          window.localStorage.setItem(`forge:last-conversation:${value.id}`, conversation.id);
        }
      }
    } catch (reason) { if (value.id === currentProject.current) setError(String(reason)); }
  };
  useEffect(() => {
    let cancelled = false;
    listProjects().then(rows => {
      if (cancelled) return;
      setProjects(rows);
      if (rows.length) void chooseProject(rows[0]);
      else setConnection('No project open');
    }).catch(reason => { if (!cancelled) { setError(String(reason)); setConnection('Storage unavailable'); } });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!project) return;
    const id = project.id;
    let previous: Tree | null = null;
    setConnection('Connecting');
    const source = watchProject(id);
    source.addEventListener('tree', event => {
      if (id !== currentProject.current) return;
      const next: Tree = JSON.parse((event as MessageEvent).data);
      setTree(next); setConnection('Live');
      const path = selectedRef.current;
      const entry = next.entries.find(item => item.path === path && item.kind === 'file');
      const before = previous?.entries.find(item => item.path === path);
      if (path && !entry && !next.truncated && !editingRef.current) {
        readSequence.current++; selectedRef.current = ''; setSelectedFile(''); setFile(null);
        fileRef.current = null;
        void selectFile(id, '').catch(reason => setError(String(reason)));
      } else if (entry && (!before || before.version !== entry.version) && !editingRef.current) void readSelected(id, path);
      previous = next;
      if (!next.truncated) setOpenedFiles(current => current.filter(item => item === selectedRef.current || next.entries.some(entry => entry.path === item && entry.kind === 'file')));
    });
    source.addEventListener('unavailable', () => { setConnection('Folder unavailable'); source.close(); });
    source.onerror = () => { if (id === currentProject.current) setConnection('Reconnecting…'); };
    return () => source.close();
  }, [project]);

  useEffect(() => {
    if (!project || !selectedFile) return;
    const id = project.id;
    const path = selectedFile;
    let cancelled = false;
    let previous: string | undefined;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const result = await getFileStamp(id, path);
        if (cancelled || currentProject.current !== id || selectedRef.current !== path) return;
        if (!result.exists) {
          if (!editingRef.current) { fileRef.current = null; setFile(null); setFileError('File was removed from disk.'); }
        } else if (previous !== result.stamp && !editingRef.current && !saveInFlight.current) {
          await readSelected(id, path);
        }
        // Keep the old stamp while editing so a later clean state reloads changes.
        if (!editingRef.current && !saveInFlight.current) previous = result.stamp;
      } catch (reason) { if (!cancelled) setError(String(reason)); }
      finally { if (!cancelled) timer = setTimeout(poll, 2000); }
    };
    void poll();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [project?.id, selectedFile]);

  const openFile = async (path: string) => {
    if (busy || !project) return;
    const id = project.id;
    const navigation = ++navigationSequence.current;
    if (!(await save()) || id !== currentProject.current || navigation !== navigationSequence.current) return;
    editingRef.current = false; setEditing(false);
    selectedRef.current = path; setSelectedFile(path); setFile(null);
    fileRef.current = null;
    if (path) setOpenedFiles(current => current.includes(path) ? current : [...current, path]);
    void readSelected(id, path);
    try { await selectFile(id, path); } catch (reason) { if (id === currentProject.current) setError(String(reason)); }
  };
  const readProjectFile = async (path: string) => {
    if (!project || !isContextPath(path)) throw new Error('This file is excluded from AI context.');
    return (await getFile(project.id, path)).content;
  };
  const addEntry = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!project || !entryKind) return;
    const id = project.id;
    setBusy(true); setError('');
    try {
      await writeFile(id, entryName.trim(), '', entryKind === 'directory');
      const next = await getTree(id);
      if (id === currentProject.current) {
        setTree(next); setEntryKind(null); setEntryName('');
        if (entryKind === 'file') {
          // Creation owns the busy state; activate the new file directly.
          if (await save()) {
            const path = entryName.trim();
            selectedRef.current = path; setSelectedFile(path);
            setOpenedFiles(current => current.includes(path) ? current : [...current, path]);
            await readSelected(id, path);
            await selectFile(id, path);
          }
        }
      }
    } catch (reason) { setError(String(reason)); }
    finally { setBusy(false); }
  };
  const newChat = async () => {
    if (!project) return;
    const id = project.id;
    try {
      const row = await createConversation(id);
      if (id === currentProject.current) {
        setConversations(current => [row, ...current]);
        setConversationId(row.id);
        window.localStorage.setItem(`forge:last-conversation:${id}`, row.id);
      }
    } catch (reason) { setError(String(reason)); }
  };
  const chooseConversation = (id: string) => {
    if (!project || id === conversationId) return;
    setConversationId(id);
    window.localStorage.setItem(`forge:last-conversation:${project.id}`, id);
  };
  const chooseBrowserProject = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files || []);
    event.target.value = '';
    if (!files.length) return;
    setBusy(true); setError('');
    try {
      const row = await importProject(files);
      setBusy(false);
      setProjects(current => [row, ...current.filter(item => item.id !== row.id)]);
      await chooseProject(row);
    } catch (reason) { setError(String(reason)); }
    finally { setBusy(false); }
  };
  const save = (): Promise<boolean> => {
    if (saveInFlight.current) return saveInFlight.current;
    if (!editingRef.current || !fileRef.current || fileRef.current.editable === false) return Promise.resolve(true);
    const pending = (async () => {
      try {
        while (editingRef.current && fileRef.current) {
          const snapshot = fileRef.current;
          const content = draftRef.current;
          setSaveStatus('Saving…');
          const result = await writeFile(currentProject.current, snapshot.path, content, false, snapshot.version);
          fileRef.current = { ...snapshot, ...result }; setFile(fileRef.current);
          editingRef.current = draftRef.current !== content;
          setEditing(editingRef.current);
        }
        setSaveStatus('Saved'); setError('');
        return true;
      } catch (reason) {
        setSaveStatus('Save failed'); setError(`Your edits are still in the editor. ${String(reason)}`);
        return false;
      } finally { saveInFlight.current = null; }
    })();
    saveInFlight.current = pending;
    return pending;
  };
  const changeContent = (content: string) => {
    if (!fileRef.current || fileRef.current.editable === false) return;
    readSequence.current++;
    draftRef.current = content; setDraft(content);
    editingRef.current = true; setEditing(true); setSaveStatus('Unsaved');
  };
  useEffect(() => {
    if (!editing) return;
    const timer = setTimeout(() => { void save(); }, 800);
    return () => clearTimeout(timer);
  }, [draft, editing]);
  const closeFile = async (path: string) => {
    if (!(await save())) return;
    const remaining = openedFiles.filter(item => item !== path);
    if (path === selectedRef.current) await openFile(remaining[Math.min(remaining.length - 1, Math.max(0, openedFiles.indexOf(path) - 1))] || '');
    setOpenedFiles(remaining);
  };
  const downloadDraft = () => {
    const url = URL.createObjectURL(new Blob([draftRef.current], { type: 'text/plain;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url; link.download = (selectedRef.current.split('/').pop() || 'file') + '.draft.txt';
    link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const reloadDisk = () => {
    if (editingRef.current && !window.confirm('Discard the unsaved editor changes and reload the file from disk? Download your draft first if you need to keep it.')) return;
    if (saveInFlight.current) return;
    editingRef.current = false; setEditing(false);
    void readSelected(currentProject.current, selectedRef.current);
  };
  const renderTree = (nodes: FileTreeNode[], depth = 0): ReactNode => nodes.map(node => node.kind === 'folder'
    ? <TreeFolder key={node.path} node={node} depth={depth} renderTree={renderTree} />
    : <button key={node.path} title={node.path} className={node.path === selectedFile ? 'selected file-node' : 'file-node'} style={{ paddingLeft: 16 + depth * 16 }} onClick={() => void openFile(node.path)}><span className="file-type">{node.name.split('.').pop()}</span><span>{node.name}</span></button>);

  return <div className="app ide-app editor-mode" style={{ '--sidebar-width': `${sidebarWidth}px` } as CSSProperties}>
    <input ref={browserPickerRef} className="browser-project-input" type="file" multiple onChange={chooseBrowserProject} {...({ webkitdirectory: 'true', directory: 'true' } as Record<string, string>)} />
    <div className="ide-titlebar"><div className="ide-wordmark"><Layers3 size={19} /><strong>forge</strong><span>LOCAL STUDIO</span></div><button className="command-search" disabled={busy} onClick={() => void chooseNativeProject()}><FolderOpen size={14} /><span>{project?.name || 'Open a project'}</span><kbd>Open folder</kbd></button><span className="demo-pill">LOCAL QWEN</span></div>
    <div className="forge-activity-rail" aria-label="Forge navigation">
      <button className={activeSection === 'explorer' ? 'active' : ''} title="Explorer" onClick={() => setActiveSection('explorer')}><Files size={20} /></button>
      <button className={activeSection === 'search' ? 'active' : ''} title="Search files" onClick={() => setActiveSection('search')}><Search size={20} /></button>
      <button className={activeSection === 'chats' ? 'active' : ''} title="Conversations" onClick={() => setActiveSection('chats')}><MessageSquare size={20} /></button>
      <button className={activeSection === 'agents' ? 'active' : ''} title="Agents" onClick={() => setActiveSection('agents')}><Bot size={20} /></button>
      <button className={activeSection === 'research' ? 'active' : ''} title="Research Results" onClick={() => setActiveSection('research')}><FlaskConical size={20} /></button>
      <button className={activeSection === 'settings' ? 'active' : ''} title="Settings" onClick={() => setActiveSection('settings')}><Settings2 size={20} /></button>
    </div>
    <aside className="sidebar workspace-sidebar">
      <PanelResizeHandle edge="left" size={sidebarWidth} onResize={setSidebarWidth} />
      {activeSection === 'explorer' && <>
        <div className="forge-sidebar-title"><span>EXPLORER</span><button disabled={busy} onClick={() => void chooseNativeProject()}>Open project</button><button disabled={busy} title="Import a copy; changes will not affect the original folder" onClick={() => browserPickerRef.current?.click()}>Import copy</button></div>
        <div className="saved-projects"><label>PROJECT<select aria-label="Saved projects" value={project?.id || ''} disabled={busy} onChange={event => { const row = projects.find(item => item.id === event.target.value); if (row) void chooseProject(row); }}><option value="" disabled>Select project</option>{projects.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label></div>
        <div className="ide-sidebar-files"><div className="explorer-heading"><span>{project?.name || 'NO PROJECT'}</span><div><button className="icon-button" title="New file" disabled={!project || busy} onClick={() => { setEntryKind('file'); setEntryName(''); }}><Plus size={15} /></button><button className="icon-button" title="New folder" disabled={!project || busy} onClick={() => { setEntryKind('directory'); setEntryName(''); }}><Folder size={15} /></button></div></div>
          <div className="project-root" title={project?.path}><strong>{project?.path || 'No project selected'}</strong><span>{files.length}</span></div>
          {entryKind && <form className="new-entry" onSubmit={addEntry}><input autoFocus aria-label="New entry path" placeholder={entryKind === 'file' ? 'src/main.py' : 'src'} value={entryName} onChange={event => setEntryName(event.target.value)} /><button disabled={busy || !entryName.trim()}>Create {entryKind}</button><button type="button" onClick={() => setEntryKind(null)}>Cancel</button></form>}
          <div className="ide-tree">{project ? <DirectoryExplorer key={project.id} projectId={project.id} selected={selectedFile} onOpen={path => void openFile(path)} /> : <div className="empty-workspace"><strong>Welcome to Forge</strong><span>Open a project to get started.</span></div>}</div>
          {tree.truncated && <p className="workspace-notice">Search and AI inventory are limited. Expand Explorer folders to access more files.</p>}
        </div>
      </>}
      {activeSection === 'search' && <section className="forge-sidebar-section"><h3>SEARCH FILES</h3><label className="search"><Search size={13} /><input autoFocus aria-label="Search project files" placeholder="Filter files…" value={query} onChange={event => setQuery(event.target.value)} /></label><div className="ide-tree">{paths.map(path => <button className="file-node" key={path} onClick={() => path.endsWith('/') ? setActiveSection('explorer') : void openFile(path)}>{path}</button>)}</div></section>}
      {activeSection === 'chats' && <section className="forge-sidebar-section chat-sidebar"><div className="chat-sidebar-header"><h3>CONVERSATIONS</h3><button className="icon-button" title="New conversation" disabled={!project || busy} onClick={() => void newChat()}><Plus size={15} /></button></div>{project && <ConversationList key={project.id} rows={conversations} selected={conversationId} onSelect={chooseConversation} onChanged={() => { void refreshConversations(project.id).catch(reason => setError(String(reason))); }} />}</section>}
      {activeSection === 'agents' && <section className="forge-sidebar-section"><h3>AGENTS</h3>{([['Code Analysis', 'code-analysis'], ['Code Review', 'code-review'], ['Debugging', 'debugging'], ['Test Generation', 'test-generation'], ['Documentation', 'documentation'], ['DevOps', 'devops']] as const).map(([label, id]) => <button className="forge-agent-item" key={id} onClick={() => { setRequestedAgent(id); setActiveSection('explorer'); }}><Bot size={14} />{label}</button>)}</section>}
      {activeSection === 'research' && <section className="forge-sidebar-section"><h3>RESEARCH RESULTS</h3><p className="forge-setting-row">Measured comparisons from this project, with their source reports and limitations.</p><button className="forge-agent-item" onClick={() => setActiveSection('explorer')}><Files size={14} />Back to workspace</button></section>}
      {activeSection === 'settings' && <section className="forge-sidebar-section"><h3>SETTINGS</h3><p className="forge-setting-row">Model <strong>Qwen 2.5 Coder</strong></p><p className="forge-setting-row">Storage <strong>PostgreSQL · forg</strong></p><p className="forge-setting-row">Workspace <strong>{project?.path || 'Not selected'}</strong></p></section>}
    </aside>
    <main className="main-shell workspace-main">
      {saveStatus === 'Save failed' && <div className="workspace-notice" role="alert">Your draft is preserved.<button onClick={() => void save()}>Retry save</button><button onClick={downloadDraft}>Download draft</button><button onClick={reloadDisk}>Reload disk version</button></div>}
      {error && <div className="workspace-notice" role="alert">{error}<button onClick={() => { void listProjects().then(rows => { setProjects(rows); setError(''); if (project) void chooseProject(project); else if (rows.length) void chooseProject(rows[0]); }).catch(reason => setError(String(reason))); }}>Retry storage</button></div>}
      {activeSection === 'research' && <ResearchResults />}
      <div style={{ display: activeSection === 'research' ? 'none' : 'contents' }}>
      {project && conversationId ? <EditorWorkspace key={project.id} code={file ? draft : ''} editorReady={Boolean(file)} previewFile={file} fileError={fileError} onRetryFile={() => { if (project) void readSelected(project.id, selectedFile); }} saveStatus={saveStatus} onCodeChange={changeContent} onSave={() => { void save(); }} openedFiles={openedFiles} onCloseFile={closeFile} selectedFile={selectedFile} files={files} openFile={openFile} readProjectFile={readProjectFile} model="Qwen 2.5 Coder" workspacePath={project.path} projectId={project.id} conversationId={conversationId} conversationTitle={conversations.find(row => row.id === conversationId)?.title || 'New conversation'} conversations={conversations} onSelectConversation={chooseConversation} onNewConversation={() => void newChat()} onMessagesChanged={() => { void refreshConversations(project.id).catch(reason => setError(String(reason))); }} focusAgent={requestedAgent} /> : <div className="workspace-welcome"><h2>{project ? 'Loading conversations…' : 'Your local engineering workspace'}</h2><p>Projects and conversations are saved in PostgreSQL.</p><button disabled={busy} onClick={() => void chooseNativeProject()}>Open / New project</button></div>}
      </div>
    </main>
    <div className="ide-statusbar"><div><FolderOpen size={12} /><span>{connection}</span><span>{project?.path}</span></div><div><span>UTF-8</span><span>PostgreSQL · forg</span></div></div>
  </div>;
}

function TreeFolder({ node, depth, renderTree }: { node: Extract<FileTreeNode, { kind: 'folder' }>; depth: number; renderTree: (nodes: FileTreeNode[], depth?: number) => ReactNode }) {
  const [expanded, setExpanded] = useState(depth === 0);
  return <div className="tree-folder"><button className="folder-node" style={{ paddingLeft: 12 + depth * 16 }} onClick={() => setExpanded(value => !value)} aria-expanded={expanded}>{expanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}{expanded ? <FolderOpen size={14} /> : <Folder size={14} />}<span>{node.name}</span></button>{expanded && renderTree(node.children, depth + 1)}</div>;
}
