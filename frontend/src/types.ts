export type Page = 'Overview' | 'Project explorer' | 'Code review' | 'Test studio' | 'Model lab' | 'Activity';

export type Issue = {
  title: string;
  file: string;
  line: number;
  severity: 'High' | 'Medium' | 'Low';
  category: string;
  detail: string;
  code: string;
  fix: string;
};

export type ContextFile = {
  path: string;
  content: string;
  start_line?: number;
  end_line?: number;
  reason?: string;
  rank?: number;
};

export type ContextCandidate = { path: string; content: string; kind: 'source' | 'test' | 'config' | 'documentation'; imported_by?: string[] };
export type ContextSelectionRequest = { selected_file: string; selected_content: string; candidates: ContextCandidate[]; mode: 'compact' | 'full' };
export type ContextSelectionResponse = { items: ContextFile[]; omitted: string[]; warnings: string[]; mode: 'compact' | 'full' };

export type KnowledgeScope = { scope: 'project' | 'current' | 'files'; paths: string[]; opened?: string };
export type Citation = { path: string; start_line: number; end_line: number; digest: string };
export type Retrieval = { status: string; mode: string; failed: string[]; sources: Citation[] };
export type ChatRequest = {
  rag?: KnowledgeScope;
  context_files?: ContextFile[];
  message: string;
  file_path?: string;
  file_content?: string;
};

export type ChatResponse = {
  answer: string;
  model: string;
  usage: {
    prompt_tokens: number;
    completion_tokens: number;
  };
};

export type AnalysisRequest = {
  context_files?: ContextFile[];
  file_path: string;
  file_content: string;
};

export type AnalysisFinding = {
  title: string;
  severity: 'high' | 'medium' | 'low';
  line: number | null;
  explanation: string;
  suggestion: string;
};

export type AnalysisResponse = {
  summary: string;
  findings: AnalysisFinding[];
  model: string;
  usage: ChatResponse['usage'];
};

export type TestGenerationRequest = {
  context_files?: ContextFile[];
  file_path: string;
  file_content: string;
  test_kind?: 'unit' | 'integration' | 'api' | 'regression';
};

export type TestGenerationResponse = {
  test_code: string;
  explanation: string;
  model: string;
  usage: ChatResponse['usage'];
};

export type AgentId = 'code-analysis' | 'code-review' | 'debugging' | 'test-generation' | 'documentation' | 'devops';

export type AgentResponse = {
  agent_id: AgentId;
  status: 'completed' | 'truncated';
  result: string;
  model: string;
  usage: ChatResponse['usage'];
  safety_flags?: string[];
};

export type AgentTeamResponse = {
  status: 'completed' | 'partial';
  results: AgentResponse[];
  total_usage: ChatResponse['usage'];
};

export type AgentWorkflowResponse = {
  retrieval?: Retrieval;
  selected_agent: AgentId;
  steps: string[];
  result: AgentResponse;
};

export type ConnectorCall = {
  name: 'documents.read' | 'github.read' | 'database.read';
  arguments: Record<string, unknown>;
};

export type ConnectorStatus = {
  sources: Record<'documents' | 'github', { status: string; detail: string; read_only: boolean }>;
  database: { available: boolean; error_code?: string; sources: { source: string; tables: Record<string, string[]> }[] };
  status_scope: string;
};

export type GitReviewResult = {
  status: 'completed' | 'no_changes' | 'git_unavailable';
  workspace_path: string;
  git_available: boolean;
  git_status: string;
  warnings: string[];
  changed_lines: Record<string, number[]>;
  review: AgentResponse | null;
};

export type GitInspectResult = {
  operation: 'status' | 'diff' | 'log';
  status: 'completed' | 'failed';
  exit_code: number;
  output: string;
  error: string;
  duration_ms: number;
  command: string[];
  workspace_path: string;
  mutating: false;
};

export type WorkflowInspection = {
  status: 'completed' | 'failed';
  nodes: string[];
  artifacts: Record<string, unknown>;
  approval_required: boolean;
};

export type BenchmarkComparison = {
  mode: 'comparison';
  agents: Record<string, Record<string, unknown>>;
  summary: Record<string, number>;
};

export type ProjectReport = {
  generated_at: string;
  artifacts: Record<string, unknown>;
  benchmarks: Record<string, unknown>;
  telemetry: Record<string, unknown>;
  verification: Record<string, unknown>;
};

export type QualityFinding = {
  path: string;
  line: number | null;
  severity: 'high' | 'medium' | 'low';
  category: 'syntax' | 'security' | 'maintainability';
  title: string;
  detail: string;
  suggestion: string;
};

export type QualityScanResult = {
  status: 'completed' | 'failed';
  workspace_path: string;
  files_scanned: number;
  metrics: Record<string, unknown>;
  skipped_files: { path: string; reason: string }[];
  scan_limited: boolean;
  findings: QualityFinding[];
  summary: Record<string, number>;
  duration_ms: number;
  mutating: false;
};

export type SecurityAuditResult = {
  status: 'completed' | 'failed';
  workspace_path: string;
  files_checked: number;
  sensitive_files: { path: string; reason: string; severity: string }[];
  quality_findings: QualityFinding[];
  summary: Record<string, number>;
  duration_ms: number;
  mutating: false;
};

export type DeployPlanResult = {
  status: 'completed';
  workspace_path: string;
  targets: string[];
  checks: string[][];
  proposed_commands: string[][];
  warnings: string[];
  approval_required: true;
  mutating: false;
};

export type ModelStatus = {
  status: 'connected' | 'unavailable';
  provider: string;
  configured_url: string;
  models: string[];
  lora_adapters?: { id: number; file: string; global_scale: number | null }[];
  adapter_agents?: string[];
  error: string | null;
  local_only: boolean;
};

export type ProjectSymbol = {
  kind: 'import' | 'function' | 'class' | 'endpoint';
  name: string;
  line: number;
  end_line: number;
};

export type DetectedFramework = {
  name: string;
  evidence: string[];
};

export type ProjectDependency = {
  name: string;
  source: string;
};

export type ProjectManifest = {
  workspace_path: string;
  files_scanned: number;
  truncated: boolean;
  languages: Record<string, number>;
  config_files: string[];
  test_files: string[];
  files: { path: string; language: string; size_bytes: number; kind: string; symbols: ProjectSymbol[] }[];
  frameworks: DetectedFramework[];
  dependencies: ProjectDependency[];
  warnings: string[];
};

export type MetricsSummary = {
  timing_summary?: { ttft_observed_requests: number; average_ttft_ms: number | null; average_visible_ttft_ms?: number | null; average_tokens_per_second: number | null; observed_generation_rounds: number };
  phase_timings?: Record<string, { count: number; failed: number; average_ms: number }>;
  phase_scope?: string;
  latest_tasks?: { trace_id: string; status: string; duration_ms: number; cost: { available: boolean; total: number | null; subtotal?: number | null; currency?: string; missing_inputs?: string[]; reason?: string }; resources: { energy?: { available: boolean; kwh: number | null; reason?: string; coverage?: { uuid: string; fraction: number; seconds: number }[] }; processes?: { peak_rss_bytes: number }[] } }[];
  events: number;
  window: string;
  by_kind: Record<string, number>;
  by_status: Record<string, number>;
  prompt_tokens: number;
  completion_tokens: number;
  average_latency_ms: number;
  completed?: number;
  success_rate?: number;
  by_kind_detail?: Record<string, {
    requests: number;
    completed: number;
    success_rate: number;
    average_latency_ms: number;
    prompt_tokens: number;
    completion_tokens: number;
  }>;
  by_route?: Record<string, { requests: number; completed: number; success_rate: number; average_latency_ms: number; prompt_tokens: number; completion_tokens: number }>;
  by_agent?: Record<string, { requests: number; completed: number; success_rate: number; average_latency_ms: number; prompt_tokens: number; completion_tokens: number }>;
  by_tool?: Record<string, { requests: number; completed: number; success_rate: number; average_latency_ms: number; prompt_tokens: number; completion_tokens: number }>;
  experiment_manifest?: {
    model_version: string | null;
    prompt_version: string | null;
    dataset_version: string | null;
    quantization: string | null;
    context_limit: number | string | null;
  };
  last_event_at: string | null;
};

export type AuditSummary = {
  events: number;
  by_operation: Record<string, number>;
  by_status: Record<string, number>;
  last_event_at: string | null;
};

export type TrajectoryEvent = {
  timestamp: string;
  trace_id: string | null;
  stage: string;
  status: string;
  agent_id?: string;
  tool_name?: string;
  approved?: boolean;
  duration_ms?: number;
  error_code?: string;
};

export type TrajectoryResult = { events: TrajectoryEvent[]; window: string; limit: number };

export type ToolCallRequest = {
  name: string;
  payload: Record<string, unknown>;
  approved: boolean;
};

export type ToolCallResponse = {
  name: string;
  permission: 'read' | 'execute';
  result: Record<string, unknown>;
};

export type GeneratedTestValidationRequest = {
  workspace_path: string;
  test_path: string;
  test_code: string;
  runner?: 'npm' | 'pytest';
  coverage?: boolean;
  approved: boolean;
};

export type GeneratedTestValidationResponse = {
  run_id: string;
  status: 'completed' | 'failed' | 'timed_out' | 'rejected';
  exit_code: number | null;
  stdout: string;
  stderr: string;
  duration_ms: number;
  command: string[];
  workspace_path: string;
  generated_test_path: string;
  test_summary?: Record<string, number>;
  failure_details?: string[];
};

export type FailureAnalysisRequest = {
  failure_details: string[];
  stdout?: string;
  stderr?: string;
  command: string[];
  file_path?: string;
  file_content?: string;
};

export type FailureAnalysisResponse = {
  summary: string;
  likely_causes: string[];
  next_steps: string[];
  confidence: 'low' | 'medium' | 'high';
  model: string;
  usage: { prompt_tokens: number; completion_tokens: number };
};

export type FileEditRequest = {
  workspace_path: string;
  file_path: string;
  expected_text: string;
  replacement_text: string;
  approved: boolean;
};

export type FileEditResponse = {
  run_id: string;
  status: 'applied' | 'conflict' | 'rejected' | 'failed';
  workspace_path: string;
  file_path: string;
  occurrence_count: number;
  backup_id?: string | null;
  message: string;
  mutating: true;
};
