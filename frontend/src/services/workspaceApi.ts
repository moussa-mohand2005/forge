import type { AgentTeamResponse, AgentWorkflowResponse, AnalysisResponse, ChatRequest, TestGenerationResponse } from '../types';
import { postChatStream } from './chatStream';

const BASE = 'http://127.0.0.1:8000/api/workspace';
export type Project = { id: string; name: string; path: string; selected_file: string };
export type Conversation = { id: string; project_id: string; title: string; updated_at?: string; pinned?: boolean; archived?: boolean };
export type WorkspaceProposal = { summary: string; applied?: boolean; changes: { path: string; content: string; expected_version: string | null }[] };
export type Message = { retrieval?: import('../types').Retrieval; id?: string; seq?: number; role: 'user' | 'assistant'; content: string; model?: string; sourceFile?: string; proposal?: WorkspaceProposal; analysis?: AnalysisResponse; generatedTests?: TestGenerationResponse; agentRun?: AgentWorkflowResponse; agentTeam?: AgentTeamResponse };
export type StoredMessage = { id: string; seq: number; role: 'user' | 'assistant'; content: string; payload: Omit<Message, 'id' | 'seq' | 'role' | 'content'> };
export type Tree = { entries: { path: string; kind: 'file' | 'directory'; version: string }[]; truncated: boolean };
export type FileContent = { path: string; content: string; version: string; kind?: 'text' | 'large-text' | 'image' | 'pdf' | 'audio' | 'video' | 'binary'; size?: number; mime?: string; editable?: boolean; next_offset?: number | null };
export type Folders = { path: string; parent: string | null; folders: { name: string; path: string }[] };

export class WorkspaceApiError extends Error {
  constructor(message: string, readonly code: string) {
    super(message);
    this.name = 'WorkspaceApiError';
  }
}

async function request<T>(path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(BASE + path, body === undefined ? undefined : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
  } catch { throw new WorkspaceApiError('Forge API is unavailable. Start the backend and retry.', 'api_unavailable'); }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new WorkspaceApiError(data?.detail || `Workspace request failed (${response.status}).`, data?.code || 'request_failed');
  if (data === null) throw new WorkspaceApiError('Forge returned an unreadable response. Retry the request.', 'invalid_response');
  return data as T;
}

export type IndexInfo = { files: number; chunks: number; vectors: number; updated_at: string | null; model: string; stage: string; processed: number };
export const knowledge = (id: string) => {
  const url = '/projects/' + id + '/knowledge';
  return {
    status: () => request<IndexInfo>(url),
    index: (rebuild: boolean) => request(url + '/index?rebuild=' + rebuild, {}),
    clear: () => request(url + '/clear', {}),
    verify: (source: import('../types').Citation) => request<{ valid: boolean }>(url + '/reference', source),
  };
};

export const listProjects = () => request<Project[]>('/projects');
export const browseFolders = (path = '.') => request<Folders>(`/folders?path=${encodeURIComponent(path)}`);
export const pickFolder = () => request<{ path: string }>('/folders/pick');
export const openProject = (path: string, create = false) => request<Project>('/projects', { path, create });
export const requestProposal = (id: string, message: string, selectedFile: string, selectedContent: string) =>
  request<WorkspaceProposal>(`/projects/${id}/proposals`, { message, selected_file: selectedFile, selected_content: selectedContent });
export const applyProposal = (id: string, proposal: WorkspaceProposal) =>
  request<{ applied: string[]; backup_path: string | null }>(`/projects/${id}/proposals/apply`, { approved: true, changes: proposal.changes });
export async function importProject(files: File[]): Promise<Project> {
  const first = files[0]?.webkitRelativePath || files[0]?.name || 'imported-project';
  const projectName = first.split('/')[0] || 'imported-project';
  const form = new FormData();
  form.append('project_name', projectName);
  files.forEach(file => form.append('files', file, file.webkitRelativePath || file.name));
  const response = await fetch(`${BASE}/projects/import`, { method: 'POST', body: form });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || 'Project import failed.');
  return data as Project;
}
export const activateProject = (id: string) => request<Project>(`/projects/${id}/activate`, {});
export const getTree = (id: string) => request<Tree>(`/projects/${id}/tree`);
export const getDirectory = (id: string, path = '', after = '') => request<{ entries: Tree['entries']; next_cursor: string | null }>(`/projects/${id}/directory?path=${encodeURIComponent(path)}&after=${encodeURIComponent(after)}`);
export const getFileStamp = (id: string, path: string) => request<{ stamp: string; exists: boolean }>(`/projects/${id}/file-stamp?path=${encodeURIComponent(path)}`);
export const getFile = (id: string, path: string) => request<FileContent>(`/projects/${id}/file?path=${encodeURIComponent(path)}`);
export const getFilePreview = (id: string, path: string, offset = 0) => request<FileContent>(`/projects/${id}/preview?path=${encodeURIComponent(path)}&offset=${offset}`);
export const fileMediaUrl = (id: string, path: string, download = false) => `${BASE}/projects/${id}/raw?path=${encodeURIComponent(path)}&download=${download}`;
export const selectFile = (id: string, path: string) => request(`/projects/${id}/selection`, { path });
export const writeFile = (id: string, path: string, content = '', directory = false, expected_version?: string) =>
  request<FileContent>(`/projects/${id}/files`, { path, content, directory, expected_version });
export const listConversations = (id: string) => request<Conversation[]>(`/projects/${id}/conversations`);
export const createConversation = (id: string) => request<Conversation>(`/projects/${id}/conversations`, {});
export const updateConversation = (id: string, changes: { title?: string; pinned?: boolean; archived?: boolean }) =>
  request<Conversation>(`/conversations/${id}/settings`, changes);
export const loadMessages = (id: string, before?: number) => request<{ messages: StoredMessage[]; has_more: boolean }>(`/conversations/${id}/messages${before ? `?before=${before}` : ''}`);
export const toMessage = (row: StoredMessage): Message => ({ ...row.payload, id: row.id, seq: row.seq, role: row.role, content: row.content });
export const saveMessage = async (id: string, message: Message): Promise<Message> => {
  const { role, content, id: messageId, seq: _seq, ...payload } = message;
  return toMessage(await request<StoredMessage>(`/conversations/${id}/messages`, { id: messageId || crypto.randomUUID(), role, content, payload }));
};
export const sendSavedChat = async (id: string, body: ChatRequest, request_id: string): Promise<Message> =>
  toMessage(await request<StoredMessage>(`/conversations/${id}/chat`, { ...body, request_id }));
export const sendSavedChatStream = async (id: string, body: ChatRequest, request_id: string, onDelta: (content: string) => void): Promise<Message> => {
  const event = await postChatStream<{ message: StoredMessage }>(`${BASE}/conversations/${id}/chat/stream`, { ...body, request_id }, onDelta);
  return toMessage(event.message);
};
export const watchProject = (id: string) => new EventSource(`${BASE}/projects/${id}/events`);
