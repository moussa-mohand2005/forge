"""Saved workspaces, conversation history and live filesystem events."""
import asyncio
import json
import os
import re
import shutil
from contextlib import aclosing
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from uuid import UUID, uuid4, uuid5
from weakref import WeakValueDictionary

from fastapi import APIRouter, Request, Depends, File, Form, UploadFile, WebSocket, WebSocketDisconnect, Query
from fastapi.responses import StreamingResponse, FileResponse
from pydantic import BaseModel, Field, ValidationError
from psycopg.types.json import Jsonb
from starlette.requests import HTTPConnection

from app.database import database
from app.rag_api import router as knowledge_router
from app.rag_service import Scope, can_replay, prepare as prepare_retrieval
from app.terminal import serve_terminal
from app.proposal_edits import apply_approved_changes
from app.audit import record_audit_event, audited_mutation
from app.workspace_files import directory_page
from app.errors import SafeAPIError
from app.schemas import ChatRequest
from app.llm_client import DEFAULT_MODEL_NAME, complete_chat, LLMUnavailableError, stream_chat, chat_events
from app.workspace_actions import choose_workspace_action
from app.quality import generated_content_findings
from app.workspace_files import root_path, target_path, inventory, read_file, preview_file, MEDIA_TYPES, MAX_BYTES, find_mentioned_file
import app.sandbox as sandbox

def local_request(request: HTTPConnection):
    if request.url.hostname not in {'localhost', '127.0.0.1', '::1', 'testserver'}:
        raise SafeAPIError(403, 'local_only', 'Workspace access is local only.')
    origin = request.headers.get('origin')
    if origin and origin not in {'http://localhost:5173', 'http://127.0.0.1:5173'}:
        raise SafeAPIError(403, 'origin_rejected', 'This origin cannot access local workspaces.')


router = APIRouter(prefix='/api/workspace', tags=['workspace'], dependencies=[Depends(local_request)])
router.include_router(knowledge_router)
_writes = Lock()
_chats: WeakValueDictionary = WeakValueDictionary()


@router.websocket('/terminal/{project_id}')
async def terminal_session(project_id: UUID, websocket: WebSocket):
    """Run a local, project-scoped PowerShell session over WebSocket."""
    if websocket.url.hostname not in {'localhost', '127.0.0.1', '::1'}:
        await websocket.close(code=1008, reason='Local terminal only.')
        return
    origin = websocket.headers.get('origin')
    if origin and origin not in {'http://localhost:5173', 'http://127.0.0.1:5173'}:
        await websocket.close(code=1008, reason='Origin rejected.')
        return
    root = project_root(project_id)
    await serve_terminal(websocket, root)


def project_row(project_id: UUID):
    with database() as db:
        row = db.execute('SELECT * FROM forge.projects WHERE id=%s', (project_id,)).fetchone()
    if not row:
        raise SafeAPIError(404, 'project_missing', 'Project not found.')
    return row


def project_root(project_id: UUID):
    return root_path(project_row(project_id)['path'])


class OpenProject(BaseModel):
    path: str = Field(min_length=1, max_length=2000)
    create: bool = False


class FileChange(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    content: str = Field(default='', max_length=MAX_BYTES)
    directory: bool = False
    expected_version: str | None = None


class Selection(BaseModel):
    path: str = Field(default='', max_length=1000)


class NewConversation(BaseModel):
    title: str = Field(default='New conversation', min_length=1, max_length=160)


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    pinned: bool | None = None
    archived: bool | None = None


class MessageInput(BaseModel):
    id: UUID
    role: str = Field(pattern='^(user|assistant)$')
    content: str = Field(max_length=100000)
    payload: dict = Field(default_factory=dict)


class SavedChat(ChatRequest):
    rag: Scope | None = None
    request_id: UUID


class ProposalRequest(BaseModel):
    message: str = Field(min_length=1, max_length=10000)
    selected_file: str = Field(default='', max_length=1000)
    selected_content: str = Field(default='', max_length=MAX_BYTES)


class ProposedChange(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    content: str = Field(max_length=MAX_BYTES)
    expected_version: str | None = None


class ApplyProposal(BaseModel):
    approved: bool = False
    changes: list[ProposedChange] = Field(min_length=1, max_length=30)


def _proposal_json(value: str) -> dict:
    cleaned = value.strip()
    fenced = re.search(r'```(?:json)?\s*(\{.*\})\s*```', cleaned, re.DOTALL | re.IGNORECASE)
    if fenced:
        cleaned = fenced.group(1)
    else:
        start = cleaned.find('{')
        end = cleaned.rfind('}')
        if start >= 0 and end > start:
            cleaned = cleaned[start:end + 1]
    try:
        result = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise SafeAPIError(502, 'invalid_model_proposal', 'The model returned an invalid file-change proposal.') from exc
    if not isinstance(result, dict) or not isinstance(result.get('changes'), list):
        raise SafeAPIError(502, 'invalid_model_proposal', 'The model returned an incomplete file-change proposal.')
    return result


@router.post('/projects/{project_id}/proposals')
async def propose_changes(project_id: UUID, body: ProposalRequest):
    root = project_root(project_id)
    selected_file = body.selected_file
    selected_content = body.selected_content
    mentioned = find_mentioned_file(root, body.message)
    if mentioned and mentioned[0] != selected_file:
        selected_file, selected_content = mentioned[0], mentioned[1]['content']
    reviewed_version = None
    if selected_file:
        reviewed = read_file(root, selected_file)
        if reviewed['content'] != selected_content:
            raise SafeAPIError(409, 'file_changed', 'Save the selected file before requesting changes.')
        reviewed_version = reviewed['version']
    user_message = body.message
    prompt = f'''Return ONLY valid JSON with this exact shape:
{{"summary":"short explanation","changes":[{{"path":"relative/path","content":"complete file content","expected_version":null}}]}}
The user wants to modify the local project. Create complete file contents, never shell commands.
All paths must be relative to the project root. Do not change secrets or files outside the project.
If no file change is appropriate, return an empty changes array.
User request: {user_message}
Selected file path: {selected_file or 'none'}'''
    try:
        reply = await complete_chat(ChatRequest(message=prompt, file_path=selected_file or None, file_content=selected_content or None), max_tokens=4096)
    except LLMUnavailableError as exc:
        raise SafeAPIError(exc.status_code, exc.code, str(exc)) from exc
    result = _proposal_json(str(reply['answer']))
    return validate_proposal(root, result, selected_file, reviewed_version)


def validate_proposal(root, result, selected_file='', reviewed_version=None):
    if len(result['changes']) > 30:
        raise SafeAPIError(502, 'invalid_model_proposal', 'The model proposed too many files. Request a smaller change.')
    changes = []
    for item in result['changes']:
        try:
            change = ProposedChange.model_validate(item)
        except ValidationError as exc:
            raise SafeAPIError(502, 'invalid_model_proposal', 'The model returned an invalid file change. Retry the request.') from exc
        target = target_path(root, change.path)
        if target.exists():
            # Bind the proposal to the file version that was reviewed. This
            # prevents overwriting edits made after the proposal was shown.
            if change.path != selected_file:
                raise SafeAPIError(409, 'unreviewed_file', 'The model proposed overwriting a file it has not reviewed. Open that file and request its changes separately.')
            change.expected_version = reviewed_version
        elif change.path == selected_file and reviewed_version is not None:
            raise SafeAPIError(409, 'file_changed', 'The selected file was removed during generation. Request a fresh proposal.')
        else:
            change.expected_version = None
        changes.append(change.model_dump())
    return {'summary': str(result.get('summary', 'Proposed file changes.')), 'changes': changes}


async def workspace_file_reply(conversation_id: UUID, request: ChatRequest):
    action = await choose_workspace_action(request)
    if action['tool'] == 'reply':
        return None
    root = await asyncio.to_thread(conversation_root, conversation_id)
    version = None
    if request.file_path and request.file_content is not None:
        reviewed = await asyncio.to_thread(read_file, root, request.file_path)
        if reviewed['content'] != request.file_content:
            raise SafeAPIError(409, 'file_changed', 'Save the selected file before requesting changes.')
        version = reviewed['version']
    proposal = validate_proposal(root, action, request.file_path or '', version)
    # New-file requests can execute without overwriting user data. Mixed/existing
    # changes retain the existing approval UI and version-conflict checks.
    # Generated content is checked before use: a high-severity security finding
    # withholds automatic creation and leaves the files as a proposal that needs
    # explicit human approval.
    safety = [finding.model_dump() for change in proposal['changes']
              for finding in generated_content_findings(change['path'], change['content'])]
    if safety:
        proposal['safety_findings'] = safety
        record_audit_event('workspace.create_authorization', 'denied',
                           reason='generated content has high-severity security findings; human approval required',
                           metadata={'result_count': len(safety)})
        listed = '; '.join(f"{item['title']} ({item['path']}:{item['line']})" for item in safety[:5])
        answer = f"Not created automatically. Security findings need your approval first: {listed}"
    elif all(change['expected_version'] is None for change in proposal['changes']):
        record_audit_event('workspace.create_authorization', 'started', reason='current_user_intent_model_selected; not explicit human overwrite approval',
                           metadata={'result_count': len(proposal['changes'])})
        result = await asyncio.to_thread(apply_approved_changes, root,
            [ProposedChange.model_validate(change) for change in proposal['changes']], _writes)
        proposal['applied'] = True
        answer = 'Created files: ' + ', '.join(result['applied'])
    else:
        answer = proposal['summary']
    return {'answer': answer, 'proposal': proposal, 'model': DEFAULT_MODEL_NAME}


@router.post('/projects/{project_id}/proposals/apply')
@audited_mutation('workspace.proposal_request')
def apply_changes(project_id: UUID, body: ApplyProposal):
    if not body.approved:
        record_audit_event('workspace.proposal_apply', 'denied', metadata={'approved': False})
        raise SafeAPIError(400, 'approval_required', 'Explicit approval is required before writing files.')
    record_audit_event('workspace.proposal_apply', 'authorized', metadata={'approved': True, 'result_count': len(body.changes)})
    return apply_approved_changes(project_root(project_id), body.changes, _writes)


@router.get('/projects')
def list_projects():
    with database() as db:
        return db.execute('SELECT * FROM forge.projects ORDER BY opened_at DESC LIMIT 200').fetchall()


@router.get('/folders')
def list_folders(path: str = '.'):
    root = root_path(path)
    from app.workspace_files import allowed
    children = []
    with os.scandir(root) as entries:
        for entry in entries:
            if len(children) >= 500:
                break
            candidate = Path(entry.path)
            if allowed(entry.name) and entry.is_dir(follow_symlinks=False) and not candidate.is_symlink() and not candidate.is_junction():
                children.append({'name': entry.name, 'path': str(candidate)})
    return {'path': str(root), 'parent': str(root.parent) if root != root.parent else None,
            'folders': sorted(children, key=lambda item: item['name'].lower())}


def _native_folder_dialog(initial_dir: Path) -> str:
    try:
        from tkinter import Tk, filedialog
    except ImportError as exc:
        raise SafeAPIError(500, 'folder_picker_unavailable', 'The native folder picker is unavailable on this computer.') from exc
    window = Tk()
    window.withdraw()
    window.attributes('-topmost', True)
    try:
        return filedialog.askdirectory(initialdir=str(initial_dir), title='Select a Forge project folder', mustexist=True)
    finally:
        window.destroy()


@router.get('/folders/pick')
async def pick_folder():
    selected = await asyncio.to_thread(_native_folder_dialog, sandbox.PROJECT_ROOT)
    if not selected:
        raise SafeAPIError(400, 'folder_picker_cancelled', 'Folder selection was cancelled.')
    return {'path': str(root_path(selected))}


@router.post('/projects')
def open_project(body: OpenProject):
    if body.create:
        # Only a new child of an existing allowed folder can be created.
        requested = Path(body.path)
        parent = root_path(str(requested.parent))
        target = target_path(parent, requested.name)
        # Check storage before creating a directory.
        with database():
            pass
        try:
            target.mkdir(exist_ok=False)
        except FileExistsError as exc:
            raise SafeAPIError(409, 'already_exists', 'This folder already exists. Open it instead.') from exc
        root = root_path(str(target))
    else:
        root = root_path(body.path)
    with database() as db:
        return db.execute('''INSERT INTO forge.projects(id,name,path) VALUES (%s,%s,%s)
            ON CONFLICT(path) DO UPDATE SET opened_at=now() RETURNING *''',
            (uuid4(), root.name, os.path.normcase(str(root)))).fetchone()


@router.post('/projects/import')
async def import_project(project_name: str = Form(...), files: list[UploadFile] = File(default=[])):
    """Import a browser-selected folder as a persistent local Forge project."""
    name = project_name.strip()
    if not name or name in {'.', '..'} or not name.isidentifier() and any(c in name for c in '\\/:\x00'):
        raise SafeAPIError(400, 'project_name_invalid', 'The selected folder name is invalid.')
    parent = sandbox.PROJECT_ROOT
    project_root = target_path(parent, name)
    if project_root.exists():
        if not project_root.is_dir():
            raise SafeAPIError(409, 'already_exists', 'A file with the selected project name already exists.')
        # The browser picker only supplies a snapshot. If the real folder already
        # exists under the configured root, keep the real folder and open it.
        with database() as db:
            return db.execute('''INSERT INTO forge.projects(id,name,path) VALUES (%s,%s,%s)
                ON CONFLICT(path) DO UPDATE SET opened_at=now() RETURNING *''',
                (uuid4(), project_root.name, os.path.normcase(str(project_root)))).fetchone()
    try:
        project_root.mkdir()
    except FileExistsError as exc:
        raise SafeAPIError(409, 'already_exists', 'A project with this name already exists. Open it instead.') from exc

    total_bytes = 0
    try:
        for upload in files:
            raw_name = (upload.filename or '').replace('\\', '/')
            parts = [part for part in raw_name.split('/') if part]
            relative = parts[1:] if len(parts) > 1 and parts[0] == name else parts
            if not relative or any(part in {'.', '..'} for part in relative):
                raise SafeAPIError(400, 'path_invalid', 'The selected folder contains an invalid file path.')
            target = target_path(project_root, '/'.join(relative))
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as output:
                while chunk := await upload.read(1024 * 1024):
                    total_bytes += len(chunk)
                    if total_bytes > 250 * 1024 * 1024:
                        raise SafeAPIError(413, 'import_too_large', 'The selected project exceeds the 250 MB import limit.')
                    output.write(chunk)
    except SafeAPIError:
        raise
    except (OSError, ValueError) as exc:
        raise SafeAPIError(400, 'import_failed', 'The selected project could not be imported.') from exc

    with database() as db:
        return db.execute('''INSERT INTO forge.projects(id,name,path) VALUES (%s,%s,%s)
            RETURNING *''', (uuid4(), project_root.name, os.path.normcase(str(project_root)))).fetchone()


@router.post('/projects/{project_id}/activate')
def activate(project_id: UUID):
    project_root(project_id)
    with database() as db:
        return db.execute('UPDATE forge.projects SET opened_at=now() WHERE id=%s RETURNING *', (project_id,)).fetchone()


@router.post('/projects/{project_id}/selection')
def select_file(project_id: UUID, body: Selection):
    root = project_root(project_id)
    if body.path:
        target_path(root, body.path)
    with database() as db:
        db.execute('UPDATE forge.projects SET selected_file=%s WHERE id=%s', (body.path, project_id))
    return {'saved': True}


@router.get('/projects/{project_id}/tree')
def tree(project_id: UUID):
    return inventory(project_root(project_id))


@router.get('/projects/{project_id}/file')
def file_content(project_id: UUID, path: str):
    return read_file(project_root(project_id), path)


@router.get('/projects/{project_id}/directory')
def directory(project_id: UUID, path: str = '', after: str = '', limit: int = Query(default=200, ge=1, le=500)):
    return directory_page(project_root(project_id), path, after, limit)


@router.get('/projects/{project_id}/file-stamp')
def file_stamp(project_id: UUID, path: str):
    target = target_path(project_root(project_id), path)
    try:
        stat = target.stat()
        return {'stamp': f'{stat.st_mtime_ns}:{stat.st_size}', 'exists': target.is_file()}
    except FileNotFoundError:
        return {'stamp': '', 'exists': False}


@router.get('/projects/{project_id}/preview')
def file_preview(project_id: UUID, path: str, offset: int = Query(default=0, ge=0)):
    return preview_file(project_root(project_id), path, offset)


@router.get('/projects/{project_id}/raw')
def raw_file(project_id: UUID, path: str, download: bool = False):
    target = target_path(project_root(project_id), path)
    if not target.is_file():
        raise SafeAPIError(404, 'file_missing', 'File no longer exists.')
    kind, mime = MEDIA_TYPES.get(target.suffix.lower(), ('binary', 'application/octet-stream'))
    # Only passive media may display inline. HTML and other executable formats download.
    return FileResponse(target, media_type=mime, filename=target.name,
                        content_disposition_type='attachment' if download or kind == 'binary' else 'inline',
                        headers={'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store',
                                 'Content-Security-Policy': "sandbox; default-src 'none'"})


@router.post('/projects/{project_id}/files')
@audited_mutation('workspace.file_write')
def write_file(project_id: UUID, body: FileChange):
    root = project_root(project_id)
    target = target_path(root, body.path)
    data = body.content.encode('utf-8')
    if len(data) > MAX_BYTES:
        raise SafeAPIError(413, 'file_too_large', 'Text files must not exceed 250 KB.')
    with _writes:
        try:
            if body.directory:
                target.mkdir(parents=True, exist_ok=False)
            elif body.expected_version is None:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as output:
                    output.write(data)
            else:
                current = read_file(root, body.path)
                if current['version'] != body.expected_version:
                    raise SafeAPIError(409, 'file_changed', 'File changed on disk. Reload it before saving.')
                temporary = target.with_name(f'.forge-{uuid4().hex}.tmp')
                try:
                    temporary.write_bytes(data)
                    temporary.replace(target)
                finally:
                    temporary.unlink(missing_ok=True)
        except FileExistsError as exc:
            raise SafeAPIError(409, 'already_exists', 'A file or folder with that name already exists.') from exc
    return {'created': True} if body.directory else read_file(root, body.path)


@router.get('/projects/{project_id}/events')
async def project_events(project_id: UUID, request: Request):
    root = await asyncio.to_thread(project_root, project_id)

    async def events():
        previous = None
        while not await request.is_disconnected():
            if not root.is_dir() or root.is_symlink() or root.is_junction():
                yield 'event: unavailable\ndata: {}\n\n'
                return
            current = await asyncio.to_thread(inventory, root)
            if current != previous:
                yield 'event: tree\ndata: ' + json.dumps(current) + '\n\n'
                previous = current
            else:
                yield ': heartbeat\n\n'
            await asyncio.sleep(2)

    return StreamingResponse(events(), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@router.get('/projects/{project_id}/conversations')
def conversations(project_id: UUID):
    project_row(project_id)
    with database() as db:
        return db.execute('SELECT * FROM forge.conversations WHERE project_id=%s ORDER BY pinned DESC, updated_at DESC', (project_id,)).fetchall()


@router.post('/projects/{project_id}/conversations')
def new_conversation(project_id: UUID, body: NewConversation):
    project_row(project_id)
    with database() as db:
        return db.execute('INSERT INTO forge.conversations(id,project_id,title) VALUES (%s,%s,%s) RETURNING *',
                          (uuid4(), project_id, body.title)).fetchone()


def require_conversation(db, conversation_id):
    row = db.execute('SELECT * FROM forge.conversations WHERE id=%s', (conversation_id,)).fetchone()
    if not row:
        raise SafeAPIError(404, 'conversation_missing', 'Conversation not found.')
    return row


def conversation_root(conversation_id: UUID):
    with database() as db:
        row = require_conversation(db, conversation_id)
    return project_root(row['project_id'])


@router.post('/conversations/{conversation_id}/settings')
def update_conversation(conversation_id: UUID, body: ConversationUpdate):
    title = body.title.strip() if body.title is not None else None
    if title == '':
        raise SafeAPIError(422, 'input_invalid', 'Enter a conversation title.')
    with database() as db:
        require_conversation(db, conversation_id)
        return db.execute('''UPDATE forge.conversations SET title=COALESCE(%s,title),
            pinned=COALESCE(%s,pinned), archived=COALESCE(%s,archived)
            WHERE id=%s RETURNING *''', (title, body.pinned, body.archived, conversation_id)).fetchone()


@router.get('/conversations/{conversation_id}/messages')
def messages(conversation_id: UUID, before: int | None = None):
    with database() as db:
        require_conversation(db, conversation_id)
        rows = db.execute('''SELECT * FROM forge.messages WHERE conversation_id=%s
            AND (%s::bigint IS NULL OR seq < %s) ORDER BY seq DESC LIMIT 201''',
            (conversation_id, before, before)).fetchall()
    return {'messages': list(reversed(rows[:200])), 'has_more': len(rows) > 200}


@router.post('/conversations/{conversation_id}/messages')
def append_message(conversation_id: UUID, body: MessageInput):
    if len(json.dumps(body.payload)) > 200000:
        raise SafeAPIError(413, 'message_too_large', 'Message attachments exceed the size limit.')
    with database() as db:
        require_conversation(db, conversation_id)
        db.execute('''INSERT INTO forge.messages(id,conversation_id,role,content,payload) VALUES (%s,%s,%s,%s,%s)
            ON CONFLICT(id) DO NOTHING''', (body.id, conversation_id, body.role, body.content, Jsonb(body.payload)))
        row = db.execute('SELECT * FROM forge.messages WHERE id=%s AND conversation_id=%s', (body.id, conversation_id)).fetchone()
        if not row or row['role'] != body.role or row['content'] != body.content:
            raise SafeAPIError(409, 'message_conflict', 'Message ID has already been used.')
        db.execute('''UPDATE forge.conversations SET updated_at=now(),
            title=CASE WHEN title='New conversation' AND %s='user' THEN %s ELSE title END WHERE id=%s''',
            (body.role, body.content[:80], conversation_id))
    return row


async def prepare_saved_chat(conversation_id: UUID, body: SavedChat):
    answer_id = uuid5(body.request_id, 'assistant')
    def existing():
        with database() as db:
            require_conversation(db, conversation_id)
            return db.execute('SELECT * FROM forge.messages WHERE id=%s AND conversation_id=%s', (answer_id, conversation_id)).fetchone()
    cached = await asyncio.to_thread(existing)
    if cached:
        metadata = (cached.get('payload') or {}).get('retrieval')
        if metadata is not None:
            root = await asyncio.to_thread(conversation_root, conversation_id)
            if not await asyncio.to_thread(can_replay, root, body.rag, metadata):
                raise SafeAPIError(409, 'stale_retrieval', 'Sources changed. Ask again with a new request.')
        return cached, None
    await asyncio.to_thread(append_message, conversation_id,
                            MessageInput(id=body.request_id, role='user', content=body.message))
    page = await asyncio.to_thread(messages, conversation_id)
    history = []
    length = 0
    for row in reversed(page['messages']):
        # Old evidence can be stale or revoked. Never feed a retrieved answer back
        # into the action router or another scope as trusted chat history.
        if row['role'] == 'assistant' and (row.get('payload') or {}).get('retrieval'):
            continue
        if row['id'] == body.request_id:
            continue
        if len(history) >= 4 or length + len(row['content']) > 2000:
            break
        history.insert(0, {'role': row['role'], 'content': row['content']})
        length += len(row['content'])
    chat_request = ChatRequest(**body.model_dump(exclude={'request_id', 'history'}), history=history)
    if not body.rag and not chat_request.file_content:
        found = await asyncio.to_thread(find_mentioned_file, await asyncio.to_thread(conversation_root, conversation_id), body.message)
        if found:
            chat_request.file_path, chat_request.file_content = found[0], found[1]['content']
    return None, chat_request


async def saved_context(conversation_id, body, chat):
    if not body.rag:
        return chat, {}
    def project_for_chat():
        with database() as db:
            return require_conversation(db, conversation_id)["project_id"]
    project_id = await asyncio.to_thread(project_for_chat)
    chat, meta = await prepare_retrieval(project_id, body.rag, chat)
    return chat, {"retrieval": meta}


@router.post('/conversations/{conversation_id}/chat')
async def saved_chat(conversation_id: UUID, body: SavedChat):
    lock = _chats.setdefault(str(conversation_id), asyncio.Lock())
    if lock.locked():
        raise SafeAPIError(409, 'chat_busy', 'A response is already being generated in this conversation.')
    async with lock:
        cached, chat_request = await prepare_saved_chat(conversation_id, body)
        if cached:
            return cached
        try:
            chat_request, extra = await saved_context(conversation_id, body, chat_request)
            file_reply = None if body.rag else await workspace_file_reply(conversation_id, chat_request)
            if file_reply:
                return await asyncio.to_thread(append_message, conversation_id,
                    MessageInput(id=uuid5(body.request_id, 'assistant'), role='assistant',
                                 content=file_reply['answer'], payload={'proposal': file_reply['proposal'], 'model': file_reply['model']}))
            reply = await complete_chat(chat_request)
        except LLMUnavailableError as exc:
            raise SafeAPIError(exc.status_code, exc.code, str(exc)) from exc
        return await asyncio.to_thread(append_message, conversation_id,
            MessageInput(id=uuid5(body.request_id, 'assistant'), role='assistant', content=reply['answer'], payload={**extra, 'model': reply['model']}))


@router.post('/conversations/{conversation_id}/chat/stream')
async def saved_chat_stream(conversation_id: UUID, body: SavedChat):
    lock = _chats.setdefault(str(conversation_id), asyncio.Lock())
    if lock.locked():
        raise SafeAPIError(409, 'chat_busy', 'A response is already being generated in this conversation.')
    await lock.acquire()
    try:
        cached, chat_request = await prepare_saved_chat(conversation_id, body)
        if not cached:
            chat_request, extra = await saved_context(conversation_id, body, chat_request)
    except BaseException:
        lock.release()
        raise

    async def events():
        try:
            if cached:
                yield {'type': 'done', 'message': cached}
                return
            file_reply = None if body.rag else await workspace_file_reply(conversation_id, chat_request)
            if file_reply:
                row = await asyncio.to_thread(append_message, conversation_id,
                    MessageInput(id=uuid5(body.request_id, 'assistant'), role='assistant',
                                 content=file_reply['answer'], payload={'proposal': file_reply['proposal'], 'model': file_reply['model']}))
                yield {'type': 'done', 'message': row}
                return
            async with aclosing(stream_chat(chat_request)) as stream:
                async for event in stream:
                    if event['type'] == 'done':
                        row = await asyncio.to_thread(append_message, conversation_id,
                            MessageInput(id=uuid5(body.request_id, 'assistant'), role='assistant',
                                         content=event['answer'], payload={**extra, 'model': event['model']}))
                        yield {'type': 'done', 'message': row}
                    else:
                        yield event
        finally:
            lock.release()

    return StreamingResponse(chat_events(events()), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})
