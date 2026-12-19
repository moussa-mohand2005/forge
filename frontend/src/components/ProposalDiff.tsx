type Props = { path: string; before: string; after: string; isNew: boolean };

function changedWindow(before: string[], after: string[]) {
  let start = 0;
  while (start < before.length && start < after.length && before[start] === after[start]) start++;
  let beforeEnd = before.length;
  let afterEnd = after.length;
  while (beforeEnd > start && afterEnd > start && before[beforeEnd - 1] === after[afterEnd - 1]) {
    beforeEnd--;
    afterEnd--;
  }
  return { start, beforeEnd, afterEnd };
}

export function ProposalDiff({ path, before, after, isNew }: Props) {
  const oldLines = isNew ? [] : before.split('\n');
  const newLines = after.split('\n');
  const { start, beforeEnd, afterEnd } = changedWindow(oldLines, newLines);
  const context = 3;
  const oldFrom = Math.max(0, start - context);
  const oldTo = Math.min(oldLines.length, beforeEnd + context);
  const newFrom = Math.max(0, start - context);
  const newTo = Math.min(newLines.length, afterEnd + context);
  const renderLines = (lines: string[], from: number, to: number, changedEnd: number, marker: '-' | '+') =>
    lines.slice(from, to).map((line, index) => {
      const lineNumber = from + index;
      const changed = lineNumber >= start && lineNumber < changedEnd;
      return <div className={changed ? marker === '-' ? 'proposal-removed' : 'proposal-added' : ''} key={`${marker}-${lineNumber}`}>
        <span className="proposal-line-number">{lineNumber + 1}</span><span>{changed ? marker : ' '}</span><code>{line || ' '}</code>
      </div>;
    });

  return <div className="proposal-diff">
    <div className="proposal-diff-heading"><strong>{path}</strong><span>{isNew ? 'New file' : before === after ? 'No content change' : 'Review changes'}</span></div>
    <div className="proposal-diff-columns">
      <section aria-label={`Before ${path}`}><h4>Before</h4><div className="proposal-diff-code">{isNew ? <p>File does not exist yet.</p> : renderLines(oldLines, oldFrom, oldTo, beforeEnd, '-')}</div></section>
      <section aria-label={`After ${path}`}><h4>After</h4><div className="proposal-diff-code">{renderLines(newLines, newFrom, newTo, afterEnd, '+')}</div></section>
    </div>
  </div>;
}
