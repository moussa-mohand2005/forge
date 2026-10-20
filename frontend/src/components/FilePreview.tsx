import { useState } from 'react';
import { fileMediaUrl, getFilePreview, type FileContent } from '../services/workspaceApi';

export function FilePreview({ file, projectId }: { file: FileContent; projectId: string }) {
  const [page, setPage] = useState(file);
  const [offsets, setOffsets] = useState([0]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [mediaFailed, setMediaFailed] = useState(false);
  const url = fileMediaUrl(projectId, file.path) + `&version=${encodeURIComponent(file.version)}`;
  const size = (file.size || 0) < 1024 ? `${file.size || 0} B` : (file.size || 0) < 1024 * 1024 ? `${((file.size || 0) / 1024).toFixed(1)} KB` : `${((file.size || 0) / (1024 * 1024)).toFixed(1)} MB`;
  const loadPage = async (next: number[]) => {
    setBusy(true); setError('');
    try {
      const result = await getFilePreview(projectId, file.path, next[next.length - 1]);
      if (result.version !== file.version) throw new Error('File changed. Reopen it to load the latest version.');
      setPage(result); setOffsets(next);
    } catch (reason) { setError(String(reason)); }
    finally { setBusy(false); }
  };
  return <section className="file-preview">
    <header><span title={file.path}>{file.path.split('/').pop()}</span><small>{size}</small>
      <a href={fileMediaUrl(projectId, file.path, true)} download>Download</a></header>
    {file.kind === 'large-text' ? <>
      <div className="file-preview-notice">Large text file · paged, read-only preview</div>
      <pre className="large-file-text" dir="ltr">{page.content}</pre>
      <nav aria-label="File pages"><button disabled={busy || offsets.length === 1} onClick={() => void loadPage(offsets.slice(0, -1))}>Previous</button><span>{busy ? 'Loading…' : `Page ${offsets.length}`}</span><button disabled={busy || page.next_offset == null} onClick={() => void loadPage([...offsets, page.next_offset!])}>Next</button></nav>
    </> : <div className="file-media-preview">
      {mediaFailed ? <p>This format cannot be displayed by this browser. Download it and open it in a compatible application.</p>
        : file.kind === 'image' ? <img src={url} alt={file.path.split('/').pop()} onError={() => setMediaFailed(true)} />
          : file.kind === 'pdf' ? <object data={url} type="application/pdf" aria-label={`Preview ${file.path}`}><p>PDF preview is unavailable. Use Download to open this file.</p></object>
            : file.kind === 'audio' ? <audio src={url} controls preload="metadata" onError={() => setMediaFailed(true)} />
              : file.kind === 'video' ? <video src={url} controls preload="metadata" onError={() => setMediaFailed(true)} />
                : <div className="file-format-info"><strong>{file.path.split('.').pop()?.toUpperCase() || 'FILE'}</strong><p>This file has no built-in preview. Download it to open it in a compatible application.</p></div>}
    </div>}
    {error && <p className="file-preview-error" role="alert">{error}</p>}
  </section>;
}
