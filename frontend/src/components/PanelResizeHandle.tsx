import { useEffect, useRef, useState } from 'react';

type Edge = 'left' | 'right' | 'bottom';

export function usePanelSize(name: string, initial: number) {
  const [size, setSize] = useState(() => {
    try {
      const saved = Number(localStorage.getItem(`forge:panel:${name}`));
      return Number.isFinite(saved) && saved >= 100 && saved <= 1200 ? saved : initial;
    } catch { return initial; }
  });
  useEffect(() => {
    try { localStorage.setItem(`forge:panel:${name}`, String(size)); } catch { /* Storage can be disabled. */ }
  }, [name, size]);
  return [size, setSize] as const;
}

export function PanelResizeHandle({ edge, size, onResize }: { edge: Edge; size: number; onResize: (size: number) => void }) {
  const drag = useRef<{ coordinate: number; size: number } | null>(null);
  const vertical = edge === 'bottom';
  const label = vertical ? 'Resize terminal panel' : `Resize ${edge} sidebar`;
  const clamp = (value: number) => {
    const limit = vertical ? window.innerHeight * .65 : window.innerWidth * .35;
    const minimum = vertical ? 120 : edge === 'left' ? 160 : 220;
    return Math.round(Math.max(Math.min(minimum, limit), Math.min(limit, value)));
  };
  return <div className={`panel-resize-handle resize-${edge}`} role="separator" tabIndex={0}
    aria-label={label} aria-orientation={vertical ? 'horizontal' : 'vertical'} aria-valuenow={Math.round(size)}
    onPointerDown={event => {
      if (event.button !== 0) return;
      event.preventDefault();
      const bounds = event.currentTarget.parentElement!.getBoundingClientRect();
      drag.current = { coordinate: vertical ? event.clientY : event.clientX, size: vertical ? bounds.height : bounds.width };
      event.currentTarget.setPointerCapture(event.pointerId);
    }}
    onPointerMove={event => {
      if (!drag.current) return;
      const delta = (vertical ? event.clientY : event.clientX) - drag.current.coordinate;
      onResize(clamp(drag.current.size + delta * (edge === 'left' ? 1 : -1)));
    }}
    onPointerUp={event => {
      drag.current = null;
      if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
    }}
    onPointerCancel={() => { drag.current = null; }}
    onLostPointerCapture={() => { drag.current = null; }}
    onKeyDown={event => {
      const increase = vertical ? 'ArrowUp' : edge === 'left' ? 'ArrowRight' : 'ArrowLeft';
      const decrease = vertical ? 'ArrowDown' : edge === 'left' ? 'ArrowLeft' : 'ArrowRight';
      if (event.key === increase || event.key === decrease) {
        event.preventDefault();
        onResize(clamp(size + (event.key === increase ? 16 : -16)));
      }
    }} />;
}
