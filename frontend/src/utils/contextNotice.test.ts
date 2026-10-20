import { describe, expect, it } from 'vitest';
import { formatContextNotice } from './contextNotice';

describe('context collection notices', () => {
  it('shows collector exclusions and backend warnings together', () => {
    const notice = formatContextNotice(2, ['missing.py: unavailable'], [], ['large.ts: partial_context']);
    expect(notice).toContain('2 related context chunks included');
    expect(notice).toContain('missing.py: unavailable');
    expect(notice).toContain('large.ts: partial_context');
  });

  it('deduplicates and bounds notices while disclosing the omitted count', () => {
    const notices = Array.from({ length: 12 }, (_, i) => `file${i}: unavailable`);
    const result = formatContextNotice(0, notices, notices);
    expect(result).toContain('4 more notices');
    expect(result.match(/file0: unavailable/g)).toHaveLength(1);
    expect(result).not.toContain('file11: unavailable');
  });
});
