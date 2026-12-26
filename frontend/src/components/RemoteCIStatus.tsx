import {useEffect, useRef, useState, type FormEvent} from 'react';

export type RemoteCIResult = {
  source: 'github_remote'; repository: string; run_id: number; requested_commit: string;
  observed_commit: string | null; binding_status: 'matched' | 'mismatch' | 'unavailable';
  status: string | null; conclusion: string | null; run_url: string | null;
  artifacts: {id: number; name: string; expired: boolean; url: string}[]; warnings: string[];
};
export type CurrentCIResult = { repository: string | null; commit_sha: string | null; remote: RemoteCIResult | null; warnings: string[] };

export function isCurrentCIResult(result: RemoteCIResult, repository: string, commit: string, run: string) {
  return result.repository.toLowerCase() === repository.trim().toLowerCase()
    && result.requested_commit === commit.trim() && result.run_id === Number(run);
}

export function RemoteCIResultView({result}: {result: RemoteCIResult}) {
  const matched = result.binding_status === 'matched';
  return <div className="workflow-output">
    <p>[GitHub remote CI] {result.repository} · run {result.run_id} · {result.binding_status}</p>
    <p>Requested commit: {result.requested_commit}</p>
    {matched ? <><p>{result.status} · {result.conclusion || 'No conclusion yet'}</p>
      {result.run_url && <a href={result.run_url} target="_blank" rel="noreferrer">Open verified workflow run</a>}
      {result.artifacts.map(a => <p key={a.id}>{a.expired ? `${a.name} (expired)` : <a href={a.url} target="_blank" rel="noreferrer">{a.name}</a>}</p>)}
    </> : <p>No CI success verified for this commit. Local checks and plans are separate.</p>}
    {result.warnings.map(warning => <p key={warning}>{warning}</p>)}
  </div>;
}

export function RemoteCIStatus({workspacePath, onCurrentChange}: {workspacePath: string; onCurrentChange?: (result: CurrentCIResult | null) => void}) {
  const [repository, setRepository] = useState('');
  const [commit, setCommit] = useState('');
  const [run, setRun] = useState('');
  const [current, setCurrent] = useState<CurrentCIResult | null>(null);
  const [checkingCurrent, setCheckingCurrent] = useState(false);
  const [currentError, setCurrentError] = useState('');
  const currentSequence = useRef(0);
  const [result, setResult] = useState<RemoteCIResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function inspectCurrent() {
    if (!workspacePath.trim()) return;
    const sequence = ++currentSequence.current;
    setCheckingCurrent(true); setCurrentError(''); setCurrent(null); onCurrentChange?.(null);
    try {
      const response = await fetch('http://127.0.0.1:8000/api/ci/current', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({workspace_path: workspacePath}),
      });
      if (!response.ok) throw new Error('Could not read CI for the current project.');
      const value = await response.json() as CurrentCIResult;
      if (sequence !== currentSequence.current) return;
      setCurrent(value);
      onCurrentChange?.(value);
      setRepository(value.repository || '');
      setCommit(value.commit_sha || '');
      setRun(value.remote?.run_id ? String(value.remote.run_id) : '');
    } catch (reason) { if (sequence === currentSequence.current) setCurrentError(reason instanceof Error ? reason.message : 'Current CI unavailable.'); }
    finally { if (sequence === currentSequence.current) setCheckingCurrent(false); }
  }
  useEffect(() => { void inspectCurrent(); return () => { currentSequence.current++; }; }, [workspacePath]);
  async function inspect(event: FormEvent) {
    event.preventDefault(); setResult(null); setError('');
    if (!repository.trim()) return setError('Enter a GitHub repository in owner/repo format.');
    if (!/^[a-f0-9]{40}$/.test(commit.trim())) return setError('Enter a full 40-character lowercase commit SHA.');
    if (!Number.isSafeInteger(Number(run)) || Number(run) < 1) return setError('Enter a positive integer for the workflow run ID.');
    setBusy(true);
    try {
      const response = await fetch('http://127.0.0.1:8000/api/ci/status', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({repository: repository.trim(), commit_sha: commit.trim(), run_id: Number(run)}),
      });
      if (!response.ok) throw new Error('Remote CI lookup failed. Check repository configuration, commit SHA and run ID.');
      setResult(await response.json() as RemoteCIResult);
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Remote CI unavailable.'); }
    finally { setBusy(false); }
  }
  return <section className="workflow-output"><h3>GitHub CI — current commit</h3>
    <button type="button" onClick={() => void inspectCurrent()} disabled={checkingCurrent}>{checkingCurrent ? 'Checking…' : 'Refresh current CI'}</button>
    {currentError && <p role="alert">{currentError}</p>}
    {current && <><p>Repository: {current.repository || 'unavailable'} · commit: {current.commit_sha?.slice(0, 12) || 'unavailable'}</p>
      {current.remote ? <RemoteCIResultView result={current.remote} /> : <p>No remote CI result verified for this exact commit.</p>}
      {current.warnings.map(warning => <p key={warning}>{warning}</p>)}</>}
    <details><summary>Verify a run manually</summary>
    <form noValidate onSubmit={event => void inspect(event)}>
      <label>Repository <input aria-label="GitHub repository" value={repository} placeholder="owner/repo" onChange={e => {setRepository(e.target.value); setResult(null);}} required /></label>
      <label>Commit <input aria-label="CI commit SHA" value={commit} pattern="[a-f0-9]{40}" onChange={e => {setCommit(e.target.value); setResult(null);}} required /></label>
      <label>Run ID <input aria-label="GitHub workflow run ID" type="number" min="1" value={run} onChange={e => {setRun(e.target.value); setResult(null);}} required /></label>
      <button type="submit" disabled={busy}>{busy ? 'Reading GitHub…' : 'Verify remote CI'}</button>
    </form>
    {error && <p role="alert">{error}</p>}{result && isCurrentCIResult(result, repository, commit, run) && <RemoteCIResultView result={result} />}
    </details>
  </section>;
}
