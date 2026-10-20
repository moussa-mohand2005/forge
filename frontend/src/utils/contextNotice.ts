/** Notices describe selection limits, not an estimated token count. */
export function formatContextNotice(count: number, ...groups: string[][]): string {
  const notices = [...new Set(groups.flat())];
  const visible = notices.slice(0, 8);
  const remainder = notices.length - visible.length;
  return `${count} related context chunks included${visible.length ? `; notices: ${visible.join('; ')}` : ''}${remainder ? `; ${remainder} more notices` : ''}`;
}
