import { describe, expect, it } from 'vitest';
import { buildChatContext } from './chatContext';

describe('buildChatContext', () => {
  it('does not send file context when no file is selected', () => {
    expect(buildChatContext('', '// Empty workspace.', [])).toEqual({});
  });
});
