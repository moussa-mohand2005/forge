import { useRef } from 'react';

export function FileEditor({ value, path, ready, onChange, onSave }: {
  value: string; path: string; ready: boolean; onChange: (value: string) => void; onSave: () => void;
}) {
  const gutter = useRef<HTMLDivElement>(null);
  const composing = useRef(false);
  if (!path) return <div className="file-editor-empty">Select a file to start editing.</div>;
  return <div className="live-file-editor" dir="ltr">
    <div className="live-line-numbers" ref={gutter} aria-hidden="true">{value.split('\n').map((_, i) => <div key={i}>{i + 1}</div>)}</div>
    <textarea key={path} aria-label={`Edit ${path}`} value={value} readOnly={!ready}
      placeholder={ready ? '' : 'Loading file…'} spellCheck={false} autoCorrect="off" autoCapitalize="off" wrap="off"
      onChange={event => onChange(event.target.value)} onBlur={onSave}
      onCompositionStart={() => { composing.current = true; }}
      onCompositionEnd={() => { composing.current = false; }}
      onScroll={event => { if (gutter.current) gutter.current.scrollTop = event.currentTarget.scrollTop; }}
      onKeyDown={event => {
        if (composing.current || event.nativeEvent.isComposing) return;
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') { event.preventDefault(); onSave(); }
        if (event.key === 'Tab' && ready && !event.ctrlKey && !event.metaKey && !event.altKey) {
          event.preventDefault();
          const input = event.currentTarget;
          const start = input.selectionStart;
          onChange(value.slice(0, start) + '  ' + value.slice(input.selectionEnd));
          requestAnimationFrame(() => { if (input.isConnected) input.setSelectionRange(start + 2, start + 2); });
        }
      }} />
  </div>;
}
