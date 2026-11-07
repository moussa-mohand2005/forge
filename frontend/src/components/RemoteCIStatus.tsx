import {useState, type FormEvent} from 'react';

export type RemoteCIResult = {
  source: 'github_remote'; repository: string; run_id: number; requested_commit: string;
  observed_commit: string | null; binding_status: 'matched' | 'mismatch' | 'unavailable';
  status: string | null; conclusion: string | null; run_url: string | null;
  artifacts: {id: number; name: string; expired: boolean; url: string}[]; warnings: string[];
};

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

export function RemoteCIStatus() {
  const [repository, setRepository] = useState('');
  const [commit, setCommit] = useState('');
  const [run, setRun] = useState('');
  const [result, setResult] = useState<RemoteCIResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function inspect(event: FormEvent) {
    event.preventDefault(); setBusy(true); setResult(null); setError('');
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
  return <details className="workflow-output"><summary>GitHub CI — remote results</summary>
    <form onSubmit={event => void inspect(event)}>
      <label>Repository <input aria-label="GitHub repository" value={repository} placeholder="owner/repo" onChange={e => {setRepository(e.target.value); setResult(null);}} required /></label>
      <label>Commit <input aria-label="CI commit SHA" value={commit} pattern="[a-f0-9]{40}" onChange={e => {setCommit(e.target.value); setResult(null);}} required /></label>
      <label>Run ID <input aria-label="GitHub workflow run ID" type="number" min="1" value={run} onChange={e => {setRun(e.target.value); setResult(null);}} required /></label>
      <button type="submit" disabled={busy}>{busy ? 'Reading GitHub…' : 'Verify remote CI'}</button>
    </form>
    {error && <p role="alert">{error}</p>}{result && isCurrentCIResult(result, repository, commit, run) && <RemoteCIResultView result={result} />}
  </details>;
}
