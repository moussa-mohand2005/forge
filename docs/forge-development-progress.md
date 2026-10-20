# Forge product development

## Constraints

Develop the existing React/TypeScript/Vite and FastAPI application on Windows.
PostgreSQL database: forg. Qwen llama-server: 127.0.0.1:8080.
Do not run tests, builds, training, or fine-tuning without user instruction.

## Changes written — 2026-09-27

- App uses the native folder picker for opening original directories. Browser
  import remains an explicitly labelled copy operation.
- Workspace roots can be existing directories outside Forge; relative file paths
  remain contained inside the selected project.
- New-file activation and adjacent-tab closing corrected.
- Conversation rename, pin, archive, restore and search added. Existing schema
  initialization adds the two boolean columns on next backend startup.
- Qwen errors carry status/code for context overflow, incomplete output, token
  limit and chat timeout. Workspace endpoints preserve these error codes.
- Chat failures restore the question. Change proposals use an explicit action.
- Chat, file analysis, test generation, and agent failures preserve their error
  codes and expose a direct retry action without losing the current request.
- Generated-test failure analysis also exposes a direct retry action.
- Workflow actions preserve a retry action for the last operation, including
  Git review, quality, security, reports, and approved checks.
- Proposals bind the selected file version before inference; overwriting an
  existing file that was not supplied for review is rejected.

## Additional changes written

- Terminal lifetime is now tied to the project, not the selected conversation.
  Per-conversation state binds asynchronous responses, drafts and failures to
  their original chat. Shells start when the Terminal is first opened.
- File navigation ignores stale async navigation, preserves file metadata after
  saving and offers retry, draft download and explicit disk reload on failure.
- Normal chat has an explicit selected-file context checkbox.
- Model error codes propagate through the other API endpoints. The tokenizer
  budget can reduce output allowance without silently truncating input files.
- Approved proposals stage writes, reject duplicate paths, validate versions
  while holding the write lock, retain backups and attempt rollback on failure.
- Editor composition events and mixed-language font fallbacks are handled.

## Large-project completion

- DirectoryExplorer loads directories independently, pages long listings, and
  refreshes expanded directories every two seconds. The bounded recursive
  inventory remains available for search and related AI context.
- A separate file-stamp endpoint monitors the selected file independently of
  the recursive inventory. Unsaved drafts are preserved on external changes.
- ConversationList is connected to the Chats sidebar. Vite pins port 5173.
- Malformed model proposals and upstream context errors have explicit messages.
- The Agents sidebar selects a real specialist. The Agent workflow can route
  tasks through the Orchestrator, include bounded related-file context, save
  the selected agent and steps in chat history, and run a coordinated
  Code-Analysis/Code-Review/Debugging team review.
- Agent and team results expose a guarded `Prepare file proposal` action;
  incomplete or partial results cannot start a proposal. Applying a proposal
  still requires explicit user approval and version validation.
- Agent transport errors preserve the backend code and are labelled in the UI
  for unavailable/busy Qwen, context overflow, token limit, incomplete output,
  and timeout cases.
- `scripts/start-forge.ps1` now validates Qwen, API, and frontend health after
  startup and rejects stale processes that only occupy a port without serving.
- The launcher limits Uvicorn reload watching to `backend/app`, so audit/runtime
  writes cannot trigger reload loops or make the API appear hung.
- Git/CI inspection is read-only by default: the editor exposes Git status,
  diff, history, AI-assisted diff review, and a CI plan; running a discovered
  check still requires explicit approval.
- Git inspection failures (missing executable, timeout, or process-start error)
  now return a bounded failed result for the UI and audit instead of a generic
  server error.
- Absolute project folders selected outside the Forge workspace root now work
  with Git inspection, CI planning, and approved local checks; path validation
  still rejects missing, linked, or inaccessible folders.

## Source review of requested features

| Requirement | Implementation inspected |
| --- | --- |
| Native project folder selection | App.chooseNativeProject; workspace_api.pick_folder/open_project; workspace_files.root_path |
| Explorer | DirectoryExplorer; workspace_files.directory_page; workspace_api.directory |
| Multiple file tabs | App.openedFiles/openFile/closeFile; EditorWorkspace code-tabs |
| Direct editing and autosave | FileEditor; App.changeContent/save; version-checked workspace_api.write_file |
| Text, images, PDF, large files | workspace_files.preview_file; FilePreview; raw_file media endpoint |
| Resizable Windows terminal | IntegratedTerminal; PanelResizeHandle; terminal.serve_terminal |
| Local Qwen chat and database history | saved_chat; llm_client.complete_chat; database; migrations/001_workspace.sql |
| Conversation organization | ConversationList; update_conversation; useConversationState |
| File updates without refresh | DirectoryExplorer polling; project_events SSE; selected-file stamp polling |
| Explicit AI changes and commands | Propose file changes action; proposal confirmation; proposal_edits; existing approved command controls |
| Arabic and Latin writing | ChatContent dir=auto; FileEditor composition handling; editor font fallback and bidi styling |
| Model errors | LLMUnavailableError codes; token_budget; inference_http_error; workspace and main endpoint mapping |
| Agent workflow | App agent selection; `/api/workflows/agent`; AgentRun/Team chat payloads; bounded related context; guarded proposals |
| Git/CI workflow | `/api/git/inspect`, `/api/git/review`, `/api/ci/plan`; editor Git status/diff/history actions; approval-gated check execution |

This was initially a source-level implementation review. Final local
verification was later run on 2026-09-29: 219 backend tests passed, 34
frontend tests passed, the frontend production build passed, security smoke
passed, documentation integrity passed, and the release-readiness gate
reported ready_for_finetuning. Live API, frontend, and Qwen health checks
also returned successfully.

Current explicit limits: text editing is capped at 250 KB; larger UTF-8 files
use a paged read-only preview. Search/automatic related context use a bounded
inventory; Explorer accesses additional folders independently. File-change
notifications normally arrive on the next two-second polling interval.
Restart the backend when next launching the product so the conversation schema
columns are installed by the existing migration initialization.

Browser visual verification remains unavailable in the current computer-use
surface; HTTP health and production build checks are recorded above.
The repeatable manual acceptance procedure is documented in
docs/manual-acceptance-checklist.md.
