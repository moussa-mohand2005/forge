import type { AgentId, AgentResponse, AgentTeamResponse, AgentWorkflowResponse, AnalysisRequest, AnalysisResponse, BenchmarkComparison, ChatRequest, ChatResponse, ContextSelectionRequest, ContextSelectionResponse, DeployPlanResult, FailureAnalysisRequest, FailureAnalysisResponse, FileEditRequest, FileEditResponse, GeneratedTestValidationRequest, GeneratedTestValidationResponse, GitInspectResult, GitReviewResult, MetricsSummary, ModelStatus, ProjectManifest, ProjectReport, QualityScanResult, SecurityAuditResult, TestGenerationRequest, TestGenerationResponse, ToolCallRequest, ToolCallResponse, WorkflowInspection } from '../types';
import { postChatStream } from './chatStream';

const API_URL = 'http://127.0.0.1:8000/api/chat';

export const askForgeStream = (request: ChatRequest, onDelta: (content: string) => void) =>
  postChatStream<ChatResponse>(API_URL + '/stream', request, onDelta);
const ANALYZE_URL = 'http://127.0.0.1:8000/api/analyze';
const GENERATE_TESTS_URL = 'http://127.0.0.1:8000/api/tests/generate';
const AGENT_URL = 'http://127.0.0.1:8000/api/agents/run';
const AGENT_TEAM_URL = 'http://127.0.0.1:8000/api/agents/team';
const WORKFLOW_URL = 'http://127.0.0.1:8000/api/workflows/inspect';
const TOOL_URL = 'http://127.0.0.1:8000/api/tools/call';
const VALIDATE_TEST_URL = 'http://127.0.0.1:8000/api/tests/validate';
const QUALITY_SCAN_URL = 'http://127.0.0.1:8000/api/quality/scan';
const METRICS_URL = 'http://127.0.0.1:8000/api/metrics/summary';
const SECURITY_AUDIT_URL = 'http://127.0.0.1:8000/api/security/audit';
const DEPLOY_PLAN_URL = 'http://127.0.0.1:8000/api/deploy/plan';
const MODEL_STATUS_URL = 'http://127.0.0.1:8000/api/model/status';
const PROJECT_MANIFEST_URL = 'http://127.0.0.1:8000/api/project/manifest';
const FAILURE_ANALYSIS_URL = 'http://127.0.0.1:8000/api/tests/analyze-failure';
const FILE_EDIT_URL = 'http://127.0.0.1:8000/api/files/edit';
const BENCHMARK_COMPARE_URL = 'http://127.0.0.1:8000/api/benchmarks/compare';
const PROJECT_REPORT_URL = 'http://127.0.0.1:8000/api/project/report';
const CONTEXT_SELECT_URL = 'http://127.0.0.1:8000/api/context/select';
const GIT_REVIEW_URL = 'http://127.0.0.1:8000/api/git/review';
const GIT_INSPECT_URL = 'http://127.0.0.1:8000/api/git/inspect';

export class ForgeApiError extends Error {
  constructor(message: string, readonly code: string) {
    super(message);
    this.name = 'ForgeApiError';
  }
}

export async function reviewGit(workspacePath: string, task?: string): Promise<GitReviewResult> {
  const response = await fetch(GIT_REVIEW_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ workspace_path: workspacePath, ...(task ? { task } : {}) }),
  });
  const payload: GitReviewResult | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge could not review the Git diff.');
  return payload as GitReviewResult;
}

export async function inspectGit(workspacePath: string, operation: GitInspectResult['operation']): Promise<GitInspectResult> {
  const response = await fetch(GIT_INSPECT_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ workspace_path: workspacePath, operation }),
  });
  const payload: GitInspectResult | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge could not inspect Git.');
  return payload as GitInspectResult;
}

export async function selectProjectContext(request: ContextSelectionRequest): Promise<ContextSelectionResponse> {
  const response = await fetch(CONTEXT_SELECT_URL, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(request) });
  const payload: ContextSelectionResponse | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge could not select project context.');
  return payload as ContextSelectionResponse;
}

export async function askForge(request: ChatRequest): Promise<ChatResponse> {
  const response = await fetch(API_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });

  const payload: ChatResponse | { detail?: string } = await response.json();
  if (!response.ok) {
    const detail = 'detail' in payload ? payload.detail : undefined;
    throw new Error(detail || 'Forge could not answer this request.');
  }

  return payload as ChatResponse;
}

export async function analyzeFile(request: AnalysisRequest): Promise<AnalysisResponse> {
  const response = await fetch(ANALYZE_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });

  const payload: AnalysisResponse | { detail?: string } = await response.json();
  if (!response.ok) {
    const detail = 'detail' in payload ? payload.detail : undefined;
    throw new Error(detail || 'Forge could not analyze this file.');
  }

  return payload as AnalysisResponse;
}

export async function generateTests(request: TestGenerationRequest): Promise<TestGenerationResponse> {
  const response = await fetch(GENERATE_TESTS_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });

  const payload: TestGenerationResponse | { detail?: string } = await response.json();
  if (!response.ok) {
    const detail = 'detail' in payload ? payload.detail : undefined;
    throw new Error(detail || 'Forge could not generate tests.');
  }

  return payload as TestGenerationResponse;
}

export async function runAgent(request: { agent_id: AgentId; task: string; file_path?: string; code?: string; language?: string }): Promise<AgentResponse> {
  const response = await fetch(AGENT_URL, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(request) });
  const payload: AgentResponse | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge agent could not complete this request.');
  return payload as AgentResponse;
}

export async function runAgentTeam(request: { agent_ids: AgentId[]; task: string; file_path?: string; code?: string; language?: string; context?: string }): Promise<AgentTeamResponse> {
  let response: Response;
  try {
    response = await fetch(AGENT_TEAM_URL, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(request) });
  } catch {
    throw new ForgeApiError('Forge API is unavailable. Start the backend and retry.', 'api_unavailable');
  }
  const payload: AgentTeamResponse | { code?: string; detail?: string } = await response.json();
  if (!response.ok) throw new ForgeApiError(('detail' in payload && payload.detail) || 'Forge agent team could not complete this request.', ('code' in payload && payload.code) || 'request_failed');
  return payload as AgentTeamResponse;
}

export async function runAgentWorkflow(request: { rag?: import('../types').KnowledgeScope & { project_id: string }; task: string; agent_id?: AgentId; file_path?: string; code?: string; language?: string; context?: string; connector_calls?: import('../types').ConnectorCall[] }): Promise<AgentWorkflowResponse> {
  let response: Response;
  try {
    response = await fetch('http://127.0.0.1:8000/api/workflows/agent', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
    });
  } catch {
    throw new ForgeApiError('Forge API is unavailable. Start the backend and retry.', 'api_unavailable');
  }
  const payload: AgentWorkflowResponse | { code?: string; detail?: string } = await response.json();
  if (!response.ok) throw new ForgeApiError(('detail' in payload && payload.detail) || 'Forge could not route this task to an agent.', ('code' in payload && payload.code) || 'request_failed');
  return payload as AgentWorkflowResponse;
}

export async function getConnectorStatus(): Promise<import('../types').ConnectorStatus> {
  const response = await fetch('http://127.0.0.1:8000/api/connectors');
  if (!response.ok) throw new Error('Connector status is unavailable. Check the backend.');
  return response.json();
}

export async function inspectWorkflow(workspacePath: string): Promise<WorkflowInspection> {
  const response = await fetch(WORKFLOW_URL, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ workspace_path: workspacePath }) });
  const payload: WorkflowInspection | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge could not inspect the project.');
  return payload as WorkflowInspection;
}

export async function callTool(request: ToolCallRequest): Promise<ToolCallResponse> {
  const response = await fetch(TOOL_URL, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(request) });
  const payload: ToolCallResponse | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge tool call was rejected.');
  return payload as ToolCallResponse;
}

export async function validateGeneratedTest(request: GeneratedTestValidationRequest): Promise<GeneratedTestValidationResponse> {
  const response = await fetch(VALIDATE_TEST_URL, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(request) });
  const payload: GeneratedTestValidationResponse | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Generated test validation was rejected.');
  return payload as GeneratedTestValidationResponse;
}

export async function getDockerReadiness(image: string): Promise<{ ready: boolean; reason?: string; image?: string; server_version?: string }> {
  const response = await fetch(`http://127.0.0.1:8000/api/sandbox/docker/readiness?image=${encodeURIComponent(image)}`);
  if (!response.ok) throw new Error('Docker sandbox readiness could not be checked.');
  return response.json();
}

export async function analyzeTestFailure(request: FailureAnalysisRequest): Promise<FailureAnalysisResponse> {
  const response = await fetch(FAILURE_ANALYSIS_URL, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(request) });
  const payload: FailureAnalysisResponse | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge could not analyze the test failure.');
  return payload as FailureAnalysisResponse;
}

export async function applyFileEdit(request: FileEditRequest): Promise<FileEditResponse> {
  const response = await fetch(FILE_EDIT_URL, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(request) });
  const payload: FileEditResponse | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge could not apply the file edit.');
  return payload as FileEditResponse;
}

export async function applyFileEditAndRevalidate(
  editRequest: FileEditRequest,
  validationRequest: GeneratedTestValidationRequest,
): Promise<{ edit: FileEditResponse; validation: GeneratedTestValidationResponse }> {
  const edit = await applyFileEdit(editRequest);
  if (edit.status !== 'applied') {
    throw new Error(edit.message || 'The exact edit was not applied, so the test was not re-run.');
  }
  const validation = await validateGeneratedTest(validationRequest);
  return { edit, validation };
}

export async function compareBenchmarks(before: Record<string, unknown>, after: Record<string, unknown>): Promise<BenchmarkComparison> {
  const response = await fetch(BENCHMARK_COMPARE_URL, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ before, after }) });
  const payload: BenchmarkComparison | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge could not compare benchmark reports.');
  return payload as BenchmarkComparison;
}

export async function getProjectReport(): Promise<ProjectReport> {
  const response = await fetch(PROJECT_REPORT_URL);
  const payload: ProjectReport | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge project report is unavailable.');
  return payload as ProjectReport;
}

export async function scanQuality(workspacePath: string): Promise<QualityScanResult> {
  const response = await fetch(QUALITY_SCAN_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ workspace_path: workspacePath }),
  });
  const payload: QualityScanResult | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge quality scan failed.');
  return payload as QualityScanResult;
}

export async function getMetricsSummary(): Promise<MetricsSummary> {
  const response = await fetch(METRICS_URL);
  const payload: MetricsSummary | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge metrics are unavailable.');
  return payload as MetricsSummary;
}

export async function getAuditSummary(): Promise<import('../types').AuditSummary> {
  const response = await fetch('http://127.0.0.1:8000/api/audit/summary');
  if (!response.ok) throw new Error('Forge audit summary is unavailable.');
  return response.json();
}

export async function getTrajectories(limit = 50): Promise<import('../types').TrajectoryResult> {
  const response = await fetch(`http://127.0.0.1:8000/api/metrics/trajectories?limit=${limit}`);
  if (!response.ok) throw new Error('Forge audit events are unavailable.');
  return response.json();
}

export async function auditSecurity(workspacePath: string): Promise<SecurityAuditResult> {
  const response = await fetch(SECURITY_AUDIT_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ workspace_path: workspacePath }),
  });
  const payload: SecurityAuditResult | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge security audit failed.');
  return payload as SecurityAuditResult;
}

export async function createDeployPlan(workspacePath: string): Promise<DeployPlanResult> {
  const response = await fetch(DEPLOY_PLAN_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ workspace_path: workspacePath }),
  });
  const payload: DeployPlanResult | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge deployment plan failed.');
  return payload as DeployPlanResult;
}

export async function getModelStatus(): Promise<ModelStatus> {
  const response = await fetch(MODEL_STATUS_URL);
  const payload: ModelStatus | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge model status is unavailable.');
  return payload as ModelStatus;
}

export async function getProjectManifest(workspacePath: string): Promise<ProjectManifest> {
  const response = await fetch(PROJECT_MANIFEST_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ workspace_path: workspacePath }),
  });
  const payload: ProjectManifest | { detail?: string } = await response.json();
  if (!response.ok) throw new Error(('detail' in payload && payload.detail) || 'Forge could not inspect the project manifest.');
  return payload as ProjectManifest;
}
