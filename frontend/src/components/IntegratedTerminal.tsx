import { useEffect, useRef, useState } from 'react';
import { Terminal as XTerm } from '@xterm/xterm';
import { FitAddon } from '@xterm/addon-fit';
import { Copy, Plus, RotateCcw, Trash2, X } from 'lucide-react';
import '@xterm/xterm/css/xterm.css';
import './terminal.css';

export function IntegratedTerminal({ projectId, visible }: { projectId: string; visible: boolean }) {
  const [sessions, setSessions] = useState<{ id: string; name: string }[]>([]);
  const [active, setActive] = useState('');
  const counter = useRef(0);
  const initialized = useRef(false);
  const add = () => {
    const session = { id: crypto.randomUUID(), name: `PowerShell ${++counter.current}` };
    setSessions(current => [...current, session]); setActive(session.id);
  };
  useEffect(() => {
    if (visible && !initialized.current) { initialized.current = true; add(); }
  }, [visible]);
  const close = (id: string) => {
    const remaining = sessions.filter(session => session.id !== id);
    setSessions(remaining);
    if (active === id) setActive(remaining[0]?.id || '');
  };
  return <div className="integrated-terminal" hidden={!visible}>
    <div className="terminal-session-tabs" role="tablist" aria-label="Terminal sessions">
      {sessions.map(session => <div key={session.id} className={session.id === active ? 'terminal-session-tab active' : 'terminal-session-tab'}>
        <button role="tab" aria-selected={session.id === active} onClick={() => setActive(session.id)}>{session.name}</button>
        <button title={`Close ${session.name}`} aria-label={`Close ${session.name}`} onClick={() => close(session.id)}><X size={12} /></button>
      </div>)}
      <button title="New PowerShell terminal" aria-label="New PowerShell terminal" onClick={add}><Plus size={15} /></button>
    </div>
    {sessions.length === 0 && <button className="terminal-empty" onClick={add}>Open a new terminal</button>}
    {sessions.map(session => <TerminalSession key={session.id} projectId={projectId} visible={visible && active === session.id} />)}
  </div>;
}

function TerminalSession({ projectId, visible }: { projectId: string; visible: boolean }) {
  const host = useRef<HTMLDivElement>(null);
  const terminal = useRef<XTerm | null>(null);
  const fit = useRef<FitAddon | null>(null);
  const [generation, setGeneration] = useState(0);
  const [status, setStatus] = useState('Connecting…');
  const [clipboardError, setClipboardError] = useState('');
  useEffect(() => {
    if (!host.current) return;
    let disposed = false;
    let socket: WebSocket | null = null;
    let frame = 0;
    let ready = false;
    let ended = false;
    const term = new XTerm({
      cursorBlink: true, cursorStyle: 'bar', fontSize: 13, lineHeight: 1.15,
      fontFamily: 'Cascadia Code, Consolas, monospace', scrollback: 5000,
      allowProposedApi: false, disableStdin: true,
      theme: { background: '#151a21', foreground: '#d1d9e4', cursor: '#e5edf7',
        selectionBackground: '#35577c', black: '#20252e', red: '#ed8796', green: '#a6da95',
        yellow: '#eed49f', blue: '#8aadf4', magenta: '#c6a0f6', cyan: '#8bd5ca', white: '#cad3f5' },
    });
    const addon = new FitAddon();
    term.loadAddon(addon); term.open(host.current);
    terminal.current = term; fit.current = addon;
    const send = (message: object) => {
      if (!disposed && socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
    };
    const dataListener = term.onData(data => {
      if (!ready) return;
      for (let i = 0; i < data.length; i += 16000) send({ type: 'input', data: data.slice(i, i + 16000) });
    });
    const resizeListener = term.onResize(({ rows, cols }) => { if (ready) send({ type: 'resize', rows, cols }); });
    term.attachCustomKeyEventHandler(event => {
      if (event.type !== 'keydown') return true;
      const key = event.key.toLowerCase();
      if ((event.ctrlKey || event.metaKey) && key === 'c' && (event.shiftKey || term.hasSelection())) {
        event.preventDefault();
        void navigator.clipboard.writeText(term.getSelection()).catch(() => setClipboardError('Copy unavailable. Use your browser copy command.'));
        return false;
      }
      if ((event.ctrlKey || event.metaKey) && event.shiftKey && key === 'v') {
        event.preventDefault();
        void navigator.clipboard.readText().then(text => { if (!disposed && ready) term.paste(text); }).catch(() => setClipboardError('Paste unavailable. Try Ctrl+V.'));
        return false;
      }
      return true;
    });
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => { if (!disposed && host.current?.clientWidth && host.current?.clientHeight) addon.fit(); });
    });
    observer.observe(host.current);
    setStatus('Connecting…');
    // React StrictMode must finish its mount replay before a shell is created.
    const timer = setTimeout(() => {
      if (disposed) return;
      if (host.current?.clientWidth && host.current?.clientHeight) addon.fit();
      socket = new WebSocket(`ws://127.0.0.1:8000/api/workspace/terminal/${projectId}`);
      socket.onopen = () => send({ type: 'start', rows: term.rows, cols: term.cols });
      socket.onmessage = event => {
        if (disposed) return;
        let message: { type: string; data?: string; code?: number };
        try { message = JSON.parse(event.data); } catch { return; }
        if (message.type === 'ready') {
          ready = true; term.options.disableStdin = false; setStatus('PowerShell');
          send({ type: 'resize', rows: term.rows, cols: term.cols });
          if (host.current?.clientHeight) term.focus();
        } else if (message.type === 'output') {
          term.write(message.data || '', () => send({ type: 'ack' }));
        } else if (message.type === 'exit' || message.type === 'error') {
          ended = true; ready = false; term.options.disableStdin = true;
          setStatus(message.type === 'exit' ? 'Exited' : 'Unavailable');
          term.writeln(`\r\n${message.data || `Process exited${message.code == null ? '' : ` (${message.code})`}.`}\r\nUse Restart to open a new shell.`);
        }
      };
      socket.onclose = () => {
        if (disposed) return;
        ready = false; term.options.disableStdin = true;
        if (!ended) { setStatus('Disconnected'); term.writeln('\r\nConnection closed. Use Restart to open a new shell.'); }
      };
      socket.onerror = () => { if (!disposed) setStatus('Connection failed'); };
    }, 0);
    return () => {
      disposed = true; ready = false;
      clearTimeout(timer); cancelAnimationFrame(frame); observer.disconnect();
      if (socket) { socket.onmessage = null; socket.onclose = null; socket.onerror = null; socket.close(); }
      dataListener.dispose(); resizeListener.dispose(); term.dispose();
      if (terminal.current === term) { terminal.current = null; fit.current = null; }
    };
  }, [projectId, generation]);
  useEffect(() => {
    if (!visible) return;
    const frame = requestAnimationFrame(() => { fit.current?.fit(); terminal.current?.focus(); });
    return () => cancelAnimationFrame(frame);
  }, [visible]);
  return <section className="terminal-session-pane" hidden={!visible}>
    <div className="terminal-actions"><span role="status">{status}</span>
      <button title="Copy selection" aria-label="Copy terminal selection" onClick={() => { void navigator.clipboard.writeText(terminal.current?.getSelection() || '').catch(() => setClipboardError('Clipboard unavailable.')); }}><Copy size={13} /></button>
      <button title="Clear screen" aria-label="Clear terminal screen" onClick={() => { terminal.current?.clear(); terminal.current?.focus(); }}><Trash2 size={13} /></button>
      <button title="Restart shell (stops current session)" aria-label="Restart shell" onClick={() => { setClipboardError(''); setGeneration(current => current + 1); }}><RotateCcw size={13} /></button>
    </div>
    <div className="xterm-host" ref={host} />
    {clipboardError && <small role="status" className="terminal-clipboard-error">{clipboardError}</small>}
  </section>;
}
