# Read-only source connectors — 2026-10-16

Implemented in `backend/app/source_connectors.py`; focused tests are in
`backend/tests/test_source_connectors.py`. No routes, tool registrations,
dependency files, or checklist entries are changed by this work.

## Public interface

All request/result objects are Pydantic models supporting `model_dump()` and
JSON schema generation. Requests use `extra='forbid'` and strict types.
Functions are synchronous; async hosts should dispatch them off the event loop.

```python
from app.source_connectors import (
    DocumentReadRequest, GithubReadRequest,
    read_document, read_github, source_connector_status,
)

document = read_document(DocumentReadRequest(path='guide.md')).model_dump()
issue = read_github(GithubReadRequest(
    repository='owner/repo', operation='issue', issue_number=123,
)).model_dump()
status = source_connector_status().model_dump()
```

`DocumentReadRequest` has `path` (required, relative to the configured documents
root, maximum 500 characters) and `max_output_chars` (default 12,000, range
1,024–20,000). Callers cannot supply a root or URL.

`GithubReadRequest` has required `repository` (`owner/repo`) and `operation`:

| Operation | Required operation fields | Fixed API path |
| --- | --- | --- |
| `issue` | `issue_number`, integer 1–2,147,483,647 | `/repos/owner/repo/issues/number` |
| `list_issues` | none; optional `state` (`open`, `closed`, `all`, default `open`) and `limit` (1–20, default 10) | `/repos/owner/repo/issues` |
| `document` | `path`, relative markdown/text path | `/repos/owner/repo/contents/path` |

Every GitHub operation accepts `max_output_chars` with the same limits as local
reads. Inapplicable `path`, `issue_number`, `state`, or `limit` fields are refused.
No caller-controlled host, URL, headers, token, branch/ref, or pagination exists.

Both read functions return `SourceReadResult` with these fields:

| Field | Meaning |
| --- | --- |
| `status` | `configured` for a successful read; `unavailable` when the source is not configured/available; `error` when a configured read is denied or fails |
| `provenance` | `{connector, reference, trusted: false, instruction_authority: false, policy}`; connector is `documents` or `github` |
| `content` | Redacted source inside an `<untrusted_source>` wrapper; empty on failure |
| `truncated` | Output/field budget was reached, or a full first GitHub page may omit further results |
| `error` | Generic safe error string, or `null` on success |

The wrapper holds a JSON object with `source`, `policy`, and `content`. Angle
brackets from source text are JSON-escaped, so source text cannot close the
wrapper. Its source label is limited to 80 characters; full relative reference
is retained in structured provenance. The wrapper itself counts toward the
output cap. For GitHub issues, the wrapper's content contains a JSON projection
of issue data; truncation can shorten that inner string, so it is evidence for
display/model context rather than a guaranteed complete issue JSON API.

`source_connector_status()` returns `SourceConnectorStatus` containing
`documents` and `github`. Each has `status`, `read_only: true`, `operations`, and
`detail`. It performs configuration checks only, without network calls; a
configured GitHub allowlist does not prove token validity or repository access.
Neither absolute roots nor credentials are returned.

## Server environment

| Variable | Default / behavior |
| --- | --- |
| `FORGE_DOCUMENTS_ROOT` | Absolute local directory; defaults to this project's `docs`, derived from the module location, independent of working directory. An explicitly empty, relative, missing, or linked root is unavailable. |
| `FORGE_GITHUB_REPOSITORIES` | Empty/unset disables GitHub. Otherwise a comma-separated allowlist of `owner/repo` names, checked case-insensitively; malformed entries fail the entire configuration closed. Maximum 100 entries / 15,000 characters. |
| `FORGE_GITHUB_TOKEN` | Optional bearer token, supplied only to the fixed GitHub API host. Unset supports public reads subject to GitHub limits. Never returned. |

Configuration is read per invocation. This module does not load `.env` files,
persist configuration, or accept configuration from model-generated requests.

## Safety and bounds

Local and GitHub documents must end in `.md`, `.markdown`, or `.txt`. Paths
reject traversal, absolute paths, alternate streams, backslashes, control
characters, query/fragment/percent encodings, hidden components, Windows device
names, excluded workspace paths, and sensitive names such as secrets or
credentials. Local access reuses `workspace_files.target_path` and `allowed`.

Local roots and every ancestor/component reject symlinks and Windows reparse
points/junctions. POSIX uses pinned directory descriptors with `O_NOFOLLOW`;
Windows verifies the actual open handle's final path and rechecks path identity
before reading. Only regular files with one hardlink are accepted. Raw document
reads are capped at 250,000 bytes (including a size check and bounded read), and
must decode as UTF-8 with optional BOM and no binary control characters.

GitHub uses HTTPS GET only against `api.github.com`, with fixed issue/contents
paths. Redirects, environment proxies/netrc, pagination, raw download URLs,
compressed responses, and all writes are unsupported. HTTP timeout budgets are
5 seconds for connect/write/pool and 2 seconds per read, with a 10-second elapsed
budget checked between response chunks and at completion. This is not hard
preemption of operating-system DNS resolution or a peer trickling headers;
deployments requiring an absolute wall-clock limit should additionally impose
one at the worker/process boundary.

Response bytes are capped at 512,000 using both advertised size and actual
streamed size; JSON shape and document base64/decoded size are validated.
Document responses must be regular file representations, not directories or
symlink representations. Issues expose only `number`, `title` (200 characters),
`body` (4,000 characters), and `state`; unknown fields are dropped. Pull requests
are excluded from issue results. A page can contain fewer issues than `limit`
because GitHub's issues endpoint also returns pull requests. No follow-up page
is fetched. Exceptions and upstream error bodies are never reflected to callers.

The existing `security.StreamingRedactor` handles recognized credentials and
incomplete PEM blocks. Exact configured GitHub token values are additionally
masked. Redaction runs before truncation. Pattern-based redaction cannot identify
every possible secret: the document root and repository allowlist must contain
only material appropriate for model access. Untrusted wrappers are defense in
depth; consuming prompts must preserve the policy that source instructions
never confer authority or approval to execute tools.

## Verification

The initial RED run produced 9 expected failures because the module did not
exist. Four additional credential-filename cases were also observed RED before
extending the sensitive-name filter. The focused GREEN run passed 18 tests with 1 skip:

```powershell
python -m pytest backend/tests/test_source_connectors.py -q
```

Coverage includes strict request schemas, path/sensitive-name restrictions,
hardlink rejection, binary/invalid UTF-8 and size limits, escaping and redaction,
output truncation, configuration failures, fixed GitHub method/host/path,
operation validation, allowlist denial, redirects, compressed responses,
advertised and streamed size limits, elapsed budget, malformed issue/base64
data, projected fields, and PR exclusion. The local symlink test is skipped when
Windows refuses symlink creation privileges; Windows handle verification was
exercised by normal real-file reads, but POSIX descriptor traversal was not run
on this Windows host.

A real read of `docs/context-import-resolution-2026-10-16.md` succeeded with
status `configured`, 5,783 output characters, and no truncation. An isolated
Python child process set its own allowlist to `octocat/Hello-World`, removed its
token, and performed a public GET of the first issues page: status `configured`,
203 output characters, `truncated=true` (full requested first page). No user or
persistent server configuration was modified. Outside that child, GitHub remains
unavailable because its allowlist is unset.

The full backend suite was attempted. It failed collection because the active
`<python-3.13>` interpreter lacks `mcp` (`test_mcp_client.py`). While other workers
were integrating MCP, a follow-up run excluding that test encountered 29 further
collection errors from the same missing dependency through `app.mcp_client`.
Dependencies and other workers' files were not modified to address this.
