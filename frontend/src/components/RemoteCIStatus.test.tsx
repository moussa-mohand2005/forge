import {renderToStaticMarkup} from 'react-dom/server';
import {expect, test} from 'vitest';
import {isCurrentCIResult, RemoteCIResultView, type RemoteCIResult} from './RemoteCIStatus';

test('a mismatched green run is never displayed as verified CI success', () => {
  const result: RemoteCIResult = {source: 'github_remote', repository: 'owner/repo', run_id: 1,
    requested_commit: 'a'.repeat(40), observed_commit: 'b'.repeat(40), binding_status: 'mismatch',
    status: 'completed', conclusion: 'success', run_url: 'https://github.com/owner/repo/actions/runs/1', artifacts: [], warnings: []};
  const html = renderToStaticMarkup(<RemoteCIResultView result={result} />);
  expect(html).toContain('No CI success verified');
  expect(html).not.toContain('Open verified workflow run');
  expect(html).not.toContain('completed');
  expect(isCurrentCIResult(result, 'owner/repo', 'a'.repeat(40), '1')).toBe(true);
  expect(isCurrentCIResult(result, 'owner/repo', 'b'.repeat(40), '1')).toBe(false);
  expect(isCurrentCIResult(result, 'other/repo', 'a'.repeat(40), '1')).toBe(false);
  expect(isCurrentCIResult(result, 'owner/repo', 'a'.repeat(40), '2')).toBe(false);
});
