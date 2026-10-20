import { useState, type ReactNode } from 'react';
import { Check, Copy } from 'lucide-react';

// Render text as React nodes; model output is never interpreted as HTML.
function inline(text: string): ReactNode[] {
  return text.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/g).map((part, i) =>
    part.startsWith('`') && part.endsWith('`') ? <code dir="ltr" key={i}>{part.slice(1, -1)}</code>
      : part.startsWith('**') && part.endsWith('**') ? <strong key={i}>{part.slice(2, -2)}</strong>
        : <span key={i}>{part}</span>);
}

function CodeBlock({ code, language }: { code: string; language: string }) {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle');
  return <div className="chat-code-block" dir="ltr">
    <div className="chat-code-header"><span>{language || 'code'}</span><button type="button" onClick={async () => {
      try { await navigator.clipboard.writeText(code); setState('copied'); }
      catch { setState('failed'); }
    }}>{state === 'copied' ? <Check size={13} /> : <Copy size={13} />}{state === 'copied' ? 'Copied' : 'Copy'}</button></div>
    <pre><code>{code}</code></pre>
    {state === 'failed' && <small role="status">Select the code and copy it manually.</small>}
  </div>;
}

export function ChatContent({ text, plain = false }: { text: string; plain?: boolean }) {
  if (plain) return <div className="chat-content">{text.split('\n').map((line, i) => <p dir="auto" key={i}>{line || '\u00a0'}</p>)}</div>;
  const lines = text.replace(/\r\n/g, '\n').split('\n');
  const blocks: ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    const key = i;
    const fence = lines[i].match(/^\s*```([\w+-]*)\s*$/);
    if (fence) {
      const code: string[] = [];
      i++;
      while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) code.push(lines[i++]);
      if (i < lines.length) i++;
      blocks.push(<CodeBlock key={key} language={fence[1]} code={code.join('\n')} />);
      continue;
    }
    if (!lines[i].trim()) { i++; continue; }
    const item = lines[i].match(/^\s*(?:(\d+)[.)]|([-*]))\s+(.+)$/);
    if (item) {
      const ordered = Boolean(item[1]);
      const items: ReactNode[] = [];
      const firstText = item[3];
      while (i < lines.length) {
        const next = lines[i].match(/^\s*(?:(\d+)[.)]|([-*]))\s+(.+)$/);
        if (!next || Boolean(next[1]) !== ordered) break;
        items.push(<li dir="auto" key={i}>{inline(next[3])}</li>); i++;
      }
      // Isolate the list direction from surrounding paragraphs and code blocks.
      const direction = /^[^A-Za-z\u0600-\u06ff]*[\u0600-\u06ff]/.test(firstText) ? 'rtl' : 'ltr';
      blocks.push(ordered ? <ol dir={direction} start={Number(item[1])} key={key}>{items}</ol> : <ul dir={direction} key={key}>{items}</ul>);
      continue;
    }
    const heading = lines[i].match(/^#{1,6}\s+(.+)$/);
    blocks.push(heading ? <h4 dir="auto" key={key}>{inline(heading[1])}</h4> : <p dir="auto" key={key}>{inline(lines[i])}</p>);
    i++;
  }
  return <div className="chat-content">{blocks}</div>;
}
