import { confirmAction } from './utils/confirmAction';
import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { PanelResizeHandle, usePanelSize } from './components/PanelResizeHandle';
import { KnowledgeBase, SourceLinks } from './components/KnowledgeBase';
import { knowledge } from './services/workspaceApi';
import type { Citation, KnowledgeScope } from './types';
import { ChatContent } from './components/ChatContent';
import { FileEditor } from './components/FileEditor';
import { IntegratedTerminal } from './components/IntegratedTerminal';
import { FilePreview } from './components/FilePreview';
import { QualitySummary } from './components/QualitySummary';
import { RemoteCIStatus, type CurrentCIResult } from './components/RemoteCIStatus';
import { ConnectorPanel } from './components/ConnectorPanel';
import { WorkflowBar, type WorkflowStep } from './components/WorkflowBar';
import { ProposalDiff } from './components/ProposalDiff';
import type { ConnectorCall } from './types';
import { useConversationState } from './components/useConversationState';
import type { FileContent } from './services/workspaceApi';
import { ArrowUp, ChevronDown, ChevronRight, Code2, Copy, PanelBottom, PanelRight, Paperclip, Plus, ShieldCheck, SlidersHorizontal, Sparkles, Square, X } from 'lucide-react';

import { analyzeFile, analyzeTestFailure, applyFileEditAndRevalidate, auditSecurity, callTool, createDeployPlan, ForgeApiError, generateTests, getAuditSummary, getDockerReadiness, getMetricsSummary, getModelStatus, getProjectManifest, getProjectReport, getTrajectories, inspectGit, inspectWorkflow, reviewGit, runAgentTeam, runAgentWorkflow, scanQuality, selectProjectContext, validateGeneratedTest } from './services/forgeApi';
import { coverageFromOutput, generatedTestDefaults, generatedTestRunner } from './utils/generatedTest';
import type { AgentId, AgentTeamResponse, AgentWorkflowResponse, AnalysisResponse, AuditSummary, DeployPlanResult, FailureAnalysisResponse, FileEditResponse, GeneratedTestValidationResponse, GitInspectResult, GitReviewResult, MetricsSummary, ModelStatus, ProjectManifest, ProjectReport, QualityScanResult, SecurityAuditResult, TestGenerationResponse, ToolCallResponse, TrajectoryResult, WorkflowInspection } from './types';
import { collectContext, isContextPath } from './utils/projectContext';
import { formatContextNotice } from './utils/contextNotice';
import { applyProposal, getFile, loadMessages, requestProposal, saveMessage, sendSavedChatStream, toMessage, type Conversation, type Message, type WorkspaceProposal } from './services/workspaceApi';

type Props = {
  previewFile: FileContent | null;
  fileError: string;
  onRetryFile: () => void;
  editorReady: boolean;
  saveStatus: string;
  onCodeChange: (value: string) => void;
  onSave: () => void;
  openedFiles: string[];
  onCloseFile: (path: string) => void;
  code: string;
  selectedFile: string;
  files: string[];
  openFile: (path: string) => void;
  model: string;
  readProjectFile: (path: string) => Promise<string>;
  workspacePath: string;
  projectId: string;
  conversationId: string;
  conversationTitle: string;
  conversations: Conversation[];
  onSelectConversation: (id: string) => void;
  onNewConversation: () => void;
  onMessagesChanged: () => void;
  focusAgent?: AgentId;
};

function highlight(line: string) {
  return line.split(/(\/\/.*$|'[^']*'|"[^"]*"|\b(?:import|from|const|return|async|await|try|catch|export|default|if|new)\b|\b\d+\b)/g).map((part, index) => (
    <span key={index} className={part.startsWith('//') ? 'syntax-comment' : /^['"]/.test(part) ? 'syntax-string' : /^(import|from|const|return|async|await|try|catch|export|default|if|new)$/.test(part) ? 'syntax-keyword' : /^\d+$/.test(part) ? 'syntax-number' : ''}>{part}</span>
  ));
}

function agentErrorMessage(reason: unknown) {
  const message = reason instanceof Error ? reason.message : 'Forge request could not be completed.';
  const code = reason instanceof ForgeApiError || (typeof reason === 'object' && reason !== null && 'code' in reason)
    ? String((reason as { code?: string }).code || '')
    : '';
  const labels: Record<string, string> = {
    model_unavailable: 'Qwen is unavailable',
    model_busy: 'Qwen is busy',
    context_too_large: 'Context too large',
    token_limit: 'Token limit reached',
    incomplete_response: 'Incomplete Qwen response',
    model_timeout: 'Qwen response timed out',
    api_unavailable: 'Forge API unavailable',
  };
  if (!code || !labels[code]) return message;
  // the backend message often already starts with the same words ("Qwen is unavailable. …")
  return message.toLowerCase().startsWith(labels[code].toLowerCase()) ? message : `${labels[code]}: ${message}`;
}

export function EditorWorkspace({ previewFile, fileError, onRetryFile, editorReady, saveStatus, onCodeChange, onSave, openedFiles, onCloseFile, code, selectedFile, files, openFile, model, readProjectFile, workspacePath, projectId, conversationId, conversationTitle, conversations, onSelectConversation, onNewConversation, onMessagesChanged, focusAgent }: Props) {
  const [contextNotice, setContextNotice] = useConversationState(conversationId, '');
  const [activeDiff, setActiveDiff] = useState<WorkspaceProposal | null>(null);
  const [pendingNavigation, setPendingNavigation] = useState<{ path: string; line: number; end?: number; digest?: string } | null>(null);
  const [assistantWidth, setAssistantWidth] = usePanelSize('right', 300);
  const [terminalHeight, setTerminalHeight] = usePanelSize('bottom', 240);
  const getContext = async () => {
    if (selectedFile && !isContextPath(selectedFile)) throw new Error('This file is excluded from AI context.');
    if (code.length > 250000 || code.startsWith('// Preview unavailable:')) throw new Error('Selected file is too large for AI context.');
    const candidates = await collectContext(selectedFile, code, files, readProjectFile);
    const selection = await selectProjectContext({
      selected_file: selectedFile,
      selected_content: code,
      mode: 'compact',
      candidates: candidates.files.map((file) => ({
        ...file,
        kind: /(?:test|spec)/i.test(file.path) ? 'test' : /(?:config|package\.json|tsconfig)/i.test(file.path) ? 'config' : 'source',
      })),
    });
    setContextNotice(formatContextNotice(selection.items.length, candidates.omitted, selection.omitted, selection.warnings));
    return selection.items;
  };
  const navigateToFinding = (path: string, line: number) => {
    if (!path || line < 1) return;
    setPendingNavigation({ path, line });
    if (path !== selectedFile) openFile(path);
  };
  useEffect(() => { setActiveDiff(null); }, [selectedFile, conversationId]);
  useEffect(() => {
    if (!pendingNavigation || pendingNavigation.path !== selectedFile || !editorReady) return;
    const editor = document.querySelector<HTMLTextAreaElement>('.live-file-editor textarea');
    if (!editor) return;
    const normalized = code.replace(/\r\n?/g, '\n');
    const lines = normalized.split('\n');
    const lineIndex = Math.min(pendingNavigation.line - 1, lines.length - 1);
    const offset = lines.slice(0, lineIndex).reduce((sum, line) => sum + line.length + 1, 0);
    const end = pendingNavigation.end ?? lineIndex + 1;
    const length = lines.slice(lineIndex, end).join('\n').length;
    let cancelled = false;
    const reveal = async () => {
      if (pendingNavigation.digest) {
        const bytes = new TextEncoder().encode(normalized.replace(/^\uFEFF/, ''));
        const hash = await crypto.subtle.digest('SHA-256', bytes);
        if (cancelled) return;
        if (Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, '0')).join('') !== pendingNavigation.digest) {
          setPendingNavigation(null);
          setError('Source changed. Ask again to refresh sources.');
          return;
        }
      }
      editor.focus();
      editor.setSelectionRange(offset, offset + length);
      editor.scrollTop = Math.max(0, (lineIndex - 3) * 20);
      setPendingNavigation(null);
    };
    void reveal();
    return () => { cancelled = true; };
  }, [pendingNavigation, selectedFile, editorReady, code]);
  const [bottomTab, setBottomTab] = useState('Output');
  const [panelOpen, setPanelOpen] = useState(true);
  const [assistantOpen, setAssistantOpen] = useState(true);
  const [question, setQuestion] = useConversationState(conversationId, '');
  const [scope, setScope] = useConversationState<KnowledgeScope | null>(conversationId, null);
  const getScope = () => {
    if (!scope) return undefined;
    if (scope.scope === 'current' && !selectedFile) throw new Error('Open a file or choose Project.');
    if (scope.scope === 'files' && !scope.paths.length) throw new Error('Select files in Knowledge Base.');
    return { ...scope, opened: selectedFile || undefined };
  };
  const openSource = async (source: Citation) => {
    try {
      if (saveStatus !== 'Saved') throw new Error('Save your changes before opening a source.');
      const result = await knowledge(projectId).verify(source);
      if (!result.valid) throw new Error('Source changed or no longer available. Ask again to refresh sources.');
      setActiveDiff(null);
      setPendingNavigation({ path: source.path, line: source.start_line, end: source.end_line, digest: source.digest });
      if (source.path !== selectedFile) openFile(source.path);
    } catch (reason) { setError(String(reason)); }
  };
  const [includeFile, setIncludeFile] = useConversationState(conversationId, false);
  const [messages, setMessages] = useConversationState<Message[]>(conversationId, []);
  const [loadingHistory, setLoadingHistory] = useConversationState(conversationId, true);
  const [hasOlder, setHasOlder] = useConversationState(conversationId, false);
  const [unsaved, setUnsaved] = useConversationState<Message[]>(conversationId, []);
  const [historyError, setHistoryError] = useConversationState(conversationId, '');
  useEffect(() => {
    let cancelled = false;
    let initial = true;
    let timer: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      try {
        const page = await loadMessages(conversationId);
        if (cancelled) return;
        const incoming = page.messages.map(toMessage);
        setMessages(current => {
          const merged = new Map(current.map(item => [item.id, item]));
          incoming.forEach(item => merged.set(item.id, item));
          return [...merged.values()].sort((a, b) => (a.seq ?? Number.MAX_SAFE_INTEGER) - (b.seq ?? Number.MAX_SAFE_INTEGER));
        });
        if (initial) { setHasOlder(page.has_more); initial = false; } setLoadingHistory(false); setHistoryError('');
      } catch (reason) { if (!cancelled) setHistoryError(String(reason)); }
      finally { if (!cancelled) timer = setTimeout(refresh, 3000); }
    };
    void refresh();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [conversationId]);
  const showOlder = async () => {
    try {
      const first = messages.find(item => item.seq)?.seq;
      const page = await loadMessages(conversationId, first);
      setMessages(current => {
        const merged = new Map(page.messages.map(toMessage).map(item => [item.id, item]));
        current.forEach(item => merged.set(item.id, item));
        return [...merged.values()];
      });
      setHasOlder(page.has_more);
    } catch (reason) { setHistoryError(String(reason)); }
  };
  const persistMessage = async (message: Message) => {
    const pending = { ...message, id: message.id || crypto.randomUUID() };
    try {
      const saved = await saveMessage(conversationId, pending);
      setMessages(current => [...current.filter(item => item.id !== saved.id), saved]);
      setUnsaved(current => current.filter(item => item.id !== saved.id));
      onMessagesChanged();
    } catch (reason) {
      setMessages(current => [...current.filter(item => item.id !== pending.id), pending]);
      setUnsaved(current => [...current.filter(item => item.id !== pending.id), pending]);
      throw reason;
    }
  };
  const [error, setError] = useConversationState(conversationId, '');
  const [isSending, setIsSending] = useConversationState(conversationId, false);
  const [streamingReply, setStreamingReply] = useConversationState(conversationId, '');
  const [isProposing, setIsProposing] = useConversationState(conversationId, false);
  const chatForm = useRef<HTMLFormElement>(null);
  const toolsMenu = useRef<HTMLDetailsElement>(null);
  const [connectorCalls, setConnectorCalls] = useConversationState<ConnectorCall[]>(conversationId, []);
  useEffect(() => {
    const closeTools = (event: PointerEvent) => {
      if (toolsMenu.current?.open && !toolsMenu.current.contains(event.target as Node)) toolsMenu.current.open = false;
    };
    document.addEventListener('pointerdown', closeTools);
    return () => document.removeEventListener('pointerdown', closeTools);
  }, []);
  const retryAnalysis = useRef<(() => void) | null>(null);
  const retryGeneration = useRef<(() => void) | null>(null);
  const retryWorkflow = useRef<(() => void) | null>(null);
  const pendingRequests = useRef(new Map<string, { current: { message: string; id: string } | null }>());
  if (!pendingRequests.current.has(conversationId)) pendingRequests.current.set(conversationId, { current: null });
  const pendingRequest = pendingRequests.current.get(conversationId)!;
  const [analysisError, setAnalysisError] = useConversationState(conversationId, '');
  const [isAnalyzing, setIsAnalyzing] = useConversationState(conversationId, false);
  const [isGeneratingTests, setIsGeneratingTests] = useConversationState(conversationId, false);
  const [testKind, setTestKind] = useState<'unit' | 'integration' | 'api' | 'regression'>('unit');
  const [testRunState, setTestRunState] = useState<Record<string, { status: WorkflowStep['status']; ready: boolean; reason?: string }>>({});
  const [selectedAgent, setSelectedAgent] = useState<AgentId>('code-analysis');
  const [agentMode, setAgentMode] = useState<'auto' | AgentId>('auto');
  useEffect(() => {
    if (focusAgent) {
      setSelectedAgent(focusAgent);
      setAgentMode(focusAgent);
    }
  }, [focusAgent]);
  const [isRunningAgent, setIsRunningAgent] = useConversationState(conversationId, false);
  const [isRunningTeam, setIsRunningTeam] = useConversationState(conversationId, false);
  const [generationError, setGenerationError] = useConversationState(conversationId, '');
  const [workflow, setWorkflow] = useState<WorkflowInspection | null>(null);
  const [workflowError, setWorkflowError] = useState('');
  const [reviewStepError, setReviewStepError] = useState(false);
  const [qualityStepError, setQualityStepError] = useState(false);
  const [ciStepError, setCiStepError] = useState(false);
  const [isInspecting, setIsInspecting] = useState(false);
  const [gitReview, setGitReview] = useState<GitReviewResult | null>(null);
  const [gitInspect, setGitInspect] = useState<GitInspectResult | null>(null);
  const [isInspectingGit, setIsInspectingGit] = useState(false);
  const [isReviewingGit, setIsReviewingGit] = useState(false);
  const [isScanningQuality, setIsScanningQuality] = useState(false);
  const [qualityScan, setQualityScan] = useState<QualityScanResult | null>(null);
  const [securityAudit, setSecurityAudit] = useState<SecurityAuditResult | null>(null);
  const [isAuditingSecurity, setIsAuditingSecurity] = useState(false);
  const [deployPlan, setDeployPlan] = useState<DeployPlanResult | null>(null);
  const [currentCI, setCurrentCI] = useState<CurrentCIResult | null>(null);
  const [isLoadingDeployPlan, setIsLoadingDeployPlan] = useState(false);
  const [modelStatus, setModelStatus] = useState<ModelStatus | null>(null);
  const [isLoadingModelStatus, setIsLoadingModelStatus] = useState(false);
  const [projectManifest, setProjectManifest] = useState<ProjectManifest | null>(null);
  const [isLoadingManifest, setIsLoadingManifest] = useState(false);
  const [metrics, setMetrics] = useState<MetricsSummary | null>(null);
  const [isLoadingMetrics, setIsLoadingMetrics] = useState(false);
  const [auditSummary, setAuditSummary] = useState<AuditSummary | null>(null);
  const [trajectories, setTrajectories] = useState<TrajectoryResult | null>(null);
  const [isLoadingAudit, setIsLoadingAudit] = useState(false);
  const [projectReport, setProjectReport] = useState<ProjectReport | null>(null);
  const [isLoadingReport, setIsLoadingReport] = useState(false);
  const [sandboxResult, setSandboxResult] = useState<ToolCallResponse | null>(null);
  const [selectedCheckIndex, setSelectedCheckIndex] = useState(0);
  const [ciCheckReadiness, setCiCheckReadiness] = useState<{ ready: boolean; reason?: string } | null>(null);
  const [backendWorkspacePath, setBackendWorkspacePath] = useState(workspacePath);
  const tabs = openedFiles;
  const workflowQuality = workflow?.artifacts.quality_scan as QualityScanResult | undefined;
  const workflowSecurity = workflow?.artifacts.security_audit as SecurityAuditResult | undefined;
  const workflowChecks = (workflow?.artifacts.ci_plan as { checks?: string[][] } | undefined)?.checks || [];
  const selectedCiCommand = workflowChecks[selectedCheckIndex] || workflowChecks[0];
  const ciCheckImage = selectedCiCommand?.[0]?.toLowerCase().startsWith('npm') || selectedCiCommand?.[0]?.toLowerCase().startsWith('npx') ? 'forge-sandbox-node:latest' : 'forge-sandbox-python:latest';
  useEffect(() => {
    if (!selectedCiCommand) { setCiCheckReadiness(null); return; }
    let cancelled = false;
    setCiCheckReadiness(null);
    getDockerReadiness(ciCheckImage).then(value => { if (!cancelled) setCiCheckReadiness(value); })
      .catch(() => { if (!cancelled) setCiCheckReadiness({ ready: false, reason: 'readiness_check_failed' }); });
    return () => { cancelled = true; };
  }, [ciCheckImage, Boolean(selectedCiCommand)]);

  const askAssistant = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const message = question.trim();
    if (!message || isSending || isProposing || loadingHistory) return;
    if (message.length > 12000) { setError('This message is too large. Keep it under 12,000 characters.'); return; }
    setQuestion('');

    setError('');
    setIsSending(true);
    setStreamingReply('');
    try {
      if (includeFile && (!selectedFile || !editorReady || previewFile?.editable === false || !isContextPath(selectedFile))) throw new Error('Select an editable text file to include it in the conversation.');
      const request = { message, context_files: [], rag: getScope(), ...(includeFile && !scope ? { file_path: selectedFile, file_content: code } : {}) };
      const signature = JSON.stringify(request);
      if (pendingRequest.current?.message !== signature) pendingRequest.current = { message: signature, id: crypto.randomUUID() };
      const response = await sendSavedChatStream(conversationId, request, pendingRequest.current.id,
        chunk => setStreamingReply(current => current + chunk));
      pendingRequest.current = null;
      if (response.proposal?.applied && response.proposal.changes[0]) openFile(response.proposal.changes[0].path);
      setMessages(current => [...current.filter(item => item.id !== response.id), response]);
      setStreamingReply('');
      const page = await loadMessages(conversationId);
      setMessages(current => {
        const merged = new Map(current.map(item => [item.id, item]));
        page.messages.map(toMessage).forEach(item => merged.set(item.id, item));
        merged.set(response.id, response);
        return [...merged.values()].sort((a, b) => (a.seq ?? 0) - (b.seq ?? 0));
      });
      onMessagesChanged();
    } catch (reason) {
      if (reason instanceof Error && 'code' in reason && reason.code === 'stale_retrieval') {
        pendingRequest.current = null;
      }
      setError(agentErrorMessage(reason));
      setQuestion(current => current || message);
    } finally {
      setIsSending(false);
    }
  };

  const proposeFileChanges = async (requestedMessage = question.trim()) => {
    const message = requestedMessage.trim();
    if (!message || isSending || isProposing || loadingHistory) return;
    if (message.length > 10000) { setError('This change request is too large. Keep it under 10,000 characters.'); return; }
    setQuestion('');
    setError(''); setIsProposing(true);
    try {
      await persistMessage({ role: 'user', content: message, sourceFile: selectedFile });
      const proposal = await requestProposal(projectId, message, selectedFile, code);
      await persistMessage({ role: 'assistant', content: proposal.summary, proposal, model, sourceFile: selectedFile });
    } catch (reason) {
      setError(agentErrorMessage(reason));
      setQuestion(current => current || message);
    } finally { setIsProposing(false); }
  };

  const runAnalysis = async () => {
    if (!selectedFile || !code.trim() || isAnalyzing) return;
    retryAnalysis.current = () => { void runAnalysis(); };
    setAnalysisError('');
    setIsAnalyzing(true);
    try {
      const response = await analyzeFile({ file_path: selectedFile, file_content: code, context_files: await getContext() });
      await persistMessage({ role: 'assistant', content: response.summary, analysis: response, sourceFile: selectedFile });
    } catch (reason) {
      setAnalysisError(agentErrorMessage(reason));
    } finally {
      setIsAnalyzing(false);
    }
  };

  const runTestGeneration = async () => {
    if (!selectedFile || !code.trim() || isGeneratingTests) return;
    retryGeneration.current = () => { void runTestGeneration(); };
    setGenerationError('');
    setIsGeneratingTests(true);
    try {
      const response = await generateTests({ file_path: selectedFile, file_content: code, test_kind: testKind, context_files: await getContext() });
      await persistMessage({ role: 'assistant', content: response.explanation, generatedTests: response, sourceFile: selectedFile });
    } catch (reason) {
      setGenerationError(agentErrorMessage(reason));
    } finally {
      setIsGeneratingTests(false);
    }
  };

  const runSelectedAgent = async () => {
    if ((!question.trim() && (!selectedFile || !code.trim())) || isRunningAgent) return;
    retryGeneration.current = () => { void runSelectedAgent(); };
    const task = question.trim() || `Analyze ${selectedFile} and report concrete, actionable findings.`;
    setQuestion('');
    setIsRunningAgent(true);
    setGenerationError('');
    try {
      const rag = getScope();
      await persistMessage({ role: 'user', content: task, sourceFile: selectedFile });
      const withCode = selectedFile && (!rag || rag.scope !== 'files' || rag.paths.includes(selectedFile));
      const relatedContext = selectedFile && !rag ? await getContext() : [];
      const response = await runAgentWorkflow({ task, ...(rag ? { rag: { ...rag, project_id: projectId } } : {}), ...(agentMode === 'auto' ? {} : { agent_id: selectedAgent }), ...(withCode ? { file_path: selectedFile, code: rag ? undefined : code, language: selectedFile.split('.').pop() } : {}), context: relatedContext.map(item => `${item.path}:\n${item.content}`).join('\n\n'), connector_calls: connectorCalls });
      await persistMessage({ role: 'assistant', content: response.result.result, sourceFile: selectedFile, agentRun: response, retrieval: response.retrieval });
    } catch (reason) {
      setGenerationError(agentErrorMessage(reason));
      setQuestion(current => current || task);
    } finally {
      setIsRunningAgent(false);
    }
  };

  const runAgentTeamReview = async () => {
    if (!selectedFile || !code.trim() || isRunningTeam) return;
    retryGeneration.current = () => { void runAgentTeamReview(); };
    const task = question.trim() || `Review ${selectedFile} as a coordinated engineering team and report confirmed findings.`;
    setQuestion('');
    setIsRunningTeam(true);
    setGenerationError('');
    try {
      await persistMessage({ role: 'user', content: task, sourceFile: selectedFile });
      const relatedContext = await getContext();
      const response: AgentTeamResponse = await runAgentTeam({ agent_ids: ['code-analysis', 'code-review', 'debugging'], task, file_path: selectedFile, code, language: selectedFile.split('.').pop(), context: relatedContext.map(item => `${item.path}:\n${item.content}`).join('\n\n') });
      await persistMessage({ role: 'assistant', content: response.results.map((item) => `[${item.agent_id}] ${item.result}`).join('\n\n'), sourceFile: selectedFile, agentTeam: response });
    } catch (reason) {
      setGenerationError(agentErrorMessage(reason));
      setQuestion(current => current || task);
    } finally {
      setIsRunningTeam(false);
    }
  };

  const inspectProject = async (destination = 'Output') => {
    if (isInspecting) return;
    retryWorkflow.current = () => { void inspectProject(destination); };
    setWorkflowError('');
    setQualityStepError(false);
    setIsInspecting(true);
    try {
      setWorkflow(await inspectWorkflow(backendWorkspacePath.trim()));
      setSandboxResult(null);
      setBottomTab(destination);
      setPanelOpen(true);
    } catch (reason) {
      setQualityStepError(true);
      setWorkflowError(reason instanceof Error ? reason.message : 'Forge could not inspect the project.');
    } finally {
      setIsInspecting(false);
    }
  };

  const runGitReview = async () => {
    if (isReviewingGit || !backendWorkspacePath.trim()) return;
    retryWorkflow.current = () => { void runGitReview(); };
    setWorkflowError('');
    setReviewStepError(false);
    setIsReviewingGit(true);
    try {
      setGitReview(await reviewGit(backendWorkspacePath.trim()));
      setBottomTab('Git & CI');
      setPanelOpen(true);
    } catch (reason) {
      setReviewStepError(true);
      setWorkflowError(reason instanceof Error ? reason.message : 'Forge could not review the Git diff.');
    } finally {
      setIsReviewingGit(false);
    }
  };

  const runGitInspect = async (operation: GitInspectResult['operation']) => {
    if (isInspectingGit || !backendWorkspacePath.trim()) return;
    retryWorkflow.current = () => { void runGitInspect(operation); };
    setWorkflowError('');
    setIsInspectingGit(true);
    try {
      setGitInspect(await inspectGit(backendWorkspacePath.trim(), operation));
      setBottomTab('Git & CI');
      setPanelOpen(true);
    } catch (reason) {
      setWorkflowError(reason instanceof Error ? reason.message : 'Forge could not inspect Git.');
    } finally {
      setIsInspectingGit(false);
    }
  };

  const runQualityScan = async () => {
    if (isScanningQuality || !backendWorkspacePath.trim()) return;
    retryWorkflow.current = () => { void runQualityScan(); };
    setWorkflowError('');
    setIsScanningQuality(true);
    try {
      setQualityScan(await scanQuality(backendWorkspacePath.trim()));
      setBottomTab('Quality');
      setPanelOpen(true);
    } catch (reason) {
      setWorkflowError(reason instanceof Error ? reason.message : 'Forge quality scan failed.');
    } finally {
      setIsScanningQuality(false);
    }
  };

  const refreshMetrics = async () => {
    if (isLoadingMetrics) return;
    retryWorkflow.current = () => { void refreshMetrics(); };
    setWorkflowError('');
    setIsLoadingMetrics(true);
    try {
      setMetrics(await getMetricsSummary());
      setBottomTab('Monitoring');
      setPanelOpen(true);
    } catch (reason) {
      setWorkflowError(reason instanceof Error ? reason.message : 'Forge metrics are unavailable.');
    } finally {
      setIsLoadingMetrics(false);
    }
  };

  const refreshAudit = async () => {
    if (isLoadingAudit) return;
    setWorkflowError(''); setIsLoadingAudit(true);
    try {
      const [summary, events] = await Promise.all([getAuditSummary(), getTrajectories(50)]);
      setAuditSummary(summary); setTrajectories(events);
      setBottomTab('Monitoring'); setPanelOpen(true);
    } catch (reason) {
      setWorkflowError(reason instanceof Error ? reason.message : 'Forge audit is unavailable.');
    } finally { setIsLoadingAudit(false); }
  };

  const refreshProjectReport = async () => {
    if (isLoadingReport) return;
    retryWorkflow.current = () => { void refreshProjectReport(); };
    setWorkflowError('');
    setIsLoadingReport(true);
    try {
      setProjectReport(await getProjectReport());
      setBottomTab('Monitoring');
      setPanelOpen(true);
    } catch (reason) {
      setWorkflowError(reason instanceof Error ? reason.message : 'Forge project report is unavailable.');
    } finally {
      setIsLoadingReport(false);
    }
  };

  const runSecurityAudit = async () => {
    if (isAuditingSecurity || !backendWorkspacePath.trim()) return;
    retryWorkflow.current = () => { void runSecurityAudit(); };
    setWorkflowError('');
    setIsAuditingSecurity(true);
    try {
      setSecurityAudit(await auditSecurity(backendWorkspacePath.trim()));
      setBottomTab('Security');
      setPanelOpen(true);
    } catch (reason) {
      setWorkflowError(reason instanceof Error ? reason.message : 'Forge security audit failed.');
    } finally {
      setIsAuditingSecurity(false);
    }
  };

  const runDeployPlan = async () => {
    if (isLoadingDeployPlan || !backendWorkspacePath.trim()) return;
    retryWorkflow.current = () => { void runDeployPlan(); };
    setWorkflowError('');
    setCiStepError(false);
    setIsLoadingDeployPlan(true);
    try {
      setDeployPlan(await createDeployPlan(backendWorkspacePath.trim()));
      setBottomTab('Git & CI');
      setPanelOpen(true);
    } catch (reason) {
      setCiStepError(true);
      setWorkflowError(reason instanceof Error ? reason.message : 'Forge deployment plan failed.');
    } finally {
      setIsLoadingDeployPlan(false);
    }
  };

  const refreshModelStatus = async () => {
    if (isLoadingModelStatus) return;
    retryWorkflow.current = () => { void refreshModelStatus(); };
    setWorkflowError('');
    setIsLoadingModelStatus(true);
    try {
      setModelStatus(await getModelStatus());
      setBottomTab('Monitoring');
      setPanelOpen(true);
    } catch (reason) {
      setWorkflowError(reason instanceof Error ? reason.message : 'Forge model status is unavailable.');
    } finally {
      setIsLoadingModelStatus(false);
    }
  };

  const inspectManifest = async () => {
    if (isLoadingManifest || !backendWorkspacePath.trim()) return;
    retryWorkflow.current = () => { void inspectManifest(); };
    setWorkflowError('');
    setIsLoadingManifest(true);
    try {
      setProjectManifest(await getProjectManifest(backendWorkspacePath.trim()));
      setBottomTab('Output');
      setPanelOpen(true);
    } catch (reason) {
      setWorkflowError(reason instanceof Error ? reason.message : 'Forge project manifest is unavailable.');
    } finally {
      setIsLoadingManifest(false);
    }
  };

  const runApprovedCheck = async () => {
    const command = workflowChecks[selectedCheckIndex] || workflowChecks[0];
    if (!command || !ciCheckReadiness?.ready || !(await confirmAction(`Run approved check: ${command.join(' ')}`, 'Run check'))) return;
    retryWorkflow.current = () => { void runApprovedCheck(); };
    setWorkflowError('');
    try {
      setSandboxResult(await callTool({ name: 'sandbox.run', payload: { workspace_path: backendWorkspacePath.trim(), command }, approved: true }));
    } catch (reason) {
      setWorkflowError(reason instanceof Error ? reason.message : 'Sandbox execution was rejected.');
    }
  };

  const fileActionReason = !selectedFile ? 'Select a source file first.'
    : !editorReady || previewFile?.editable === false ? 'Open an editable text file first.'
    : !code.trim() ? 'The selected file is empty.' : undefined;
  const latestGeneratedTest = [...messages].reverse().find(message => message.generatedTests && message.sourceFile === selectedFile);
  const selectedTestState = testRunState[selectedFile];
  const workflowSteps: WorkflowStep[] = [
    {
      id: 'analysis', label: 'Analyze',
      status: isAnalyzing ? 'running' : analysisError ? 'failed' : messages.some(message => message.analysis && message.sourceFile === selectedFile) ? 'done' : 'ready',
      disabledReason: fileActionReason, onClick: () => void runAnalysis(),
    },
    {
      id: 'review', label: 'Review',
      status: isReviewingGit ? 'running' : reviewStepError || gitReview?.status === 'git_unavailable' ? 'failed' : gitReview ? 'done' : 'ready',
      disabledReason: !backendWorkspacePath.trim() ? 'Open a project first.' : undefined,
      onClick: () => void runGitReview(),
    },
    {
      id: 'generate', label: 'Generate tests',
      status: isGeneratingTests ? 'running' : generationError ? 'failed' : latestGeneratedTest ? 'done' : 'ready',
      disabledReason: fileActionReason, onClick: () => void runTestGeneration(),
    },
    {
      id: 'run', label: 'Run tests', status: selectedTestState?.status || 'ready',
      disabledReason: !latestGeneratedTest ? 'Generate tests for the selected file first.' : !selectedTestState?.ready ? selectedTestState?.reason || 'Checking Docker sandbox readiness.' : undefined,
      onClick: () => {
        const cards = [...document.querySelectorAll<HTMLElement>('.test-generation-message')].filter(element => element.dataset.sourceFile === selectedFile);
        const card = cards[cards.length - 1];
        card?.scrollIntoView({ behavior: 'smooth', block: 'center' });
        card?.querySelector<HTMLButtonElement>('.generated-test-runner > button')?.click();
      },
    },
    {
      id: 'quality', label: 'Quality & security',
      status: isInspecting ? 'running' : qualityStepError ? 'failed' : workflow?.status === 'completed' ? 'done' : 'ready',
      disabledReason: !backendWorkspacePath.trim() ? 'Open a project first.' : undefined,
      onClick: () => void inspectProject('Quality'),
    },
    {
      id: 'ci', label: 'CI / deploy',
      status: isLoadingDeployPlan ? 'running' : ciStepError ? 'failed' : deployPlan ? 'done' : 'ready',
      disabledReason: !backendWorkspacePath.trim() ? 'Open a project first.' : undefined,
      onClick: () => void runDeployPlan(),
    },
  ];

  return <div className={`ide-workbench ${activeDiff ? 'diff-open' : ''} ${assistantOpen ? '' : 'assistant-collapsed'}`} style={{ '--assistant-width': `${assistantWidth}px`, '--terminal-height': `${terminalHeight}px` } as CSSProperties}>
    <div className="code-column">
      <WorkflowBar steps={workflowSteps} testKind={testKind} onTestKindChange={setTestKind} />
      <div className="editor-tab-strip">
      <div className="code-tabs" aria-label="Open files">
        {tabs.map((path) => <div className={`code-tab ${selectedFile === path && !activeDiff ? 'active' : ''}`} key={path} title={path}><button onClick={() => { setActiveDiff(null); openFile(path); }} aria-current={selectedFile === path && !activeDiff ? 'page' : undefined}><span className="file-type">{path.split('.').pop()?.slice(0, 5) || 'file'}</span><span className="tab-filename">{path.split('/').pop()}</span>{selectedFile === path && saveStatus !== 'Saved' && <span className="tab-dirty" aria-label={saveStatus}>●</span>}</button><button className="tab-close" aria-label={`Close ${path}`} onClick={() => onCloseFile(path)}><X size={13} /></button></div>)}
        {activeDiff && <div className="code-tab active" title="Proposal diff"><button aria-current="page" onClick={() => {}}>Diff: {activeDiff.changes[0]?.path || 'proposal'}</button><button className="tab-close" aria-label="Close proposal diff" onClick={() => setActiveDiff(null)}><X size={13} /></button></div>}
      </div>
      <div className="editor-layout-controls" aria-label="Editor layout">
        <button type="button" aria-label="Toggle bottom panel" aria-controls="forge-bottom-panel" aria-pressed={panelOpen} title="Toggle bottom panel" onClick={() => setPanelOpen(open => !open)}><PanelBottom size={16} /></button>
        <button type="button" aria-label="Toggle Forge assistant" aria-controls="forge-assistant-panel" aria-pressed={assistantOpen} title="Toggle Forge assistant" onClick={() => setAssistantOpen(open => !open)}><PanelRight size={16} /></button>
      </div>
      </div>
      <div className="code-breadcrumbs">{activeDiff ? <span>PROPOSAL <ChevronRight size={12} /> {activeDiff.changes.map(change => change.path).join(', ')}</span> : selectedFile.split('/').map((segment, index) => <span key={`${segment}-${index}`}>{index > 0 && <ChevronRight size={12} />} {segment}</span>)}<span className="file-save-status" role="status">{!activeDiff && selectedFile ? (fileError ? 'Unavailable' : editorReady ? (previewFile?.editable === false ? 'Preview' : saveStatus) : 'Loading…') : ''}</span>{saveStatus === 'Save failed' && <button className="file-save-retry" onClick={onSave}>Retry save</button>}</div>
      <div className="source-container editable-source">{activeDiff ? <CentralProposalPreview projectId={projectId} proposal={activeDiff} onClose={() => setActiveDiff(null)} /> : fileError ? <div className="file-editor-empty" role="alert"><p>{fileError}</p><button className="file-save-retry" onClick={onRetryFile}>Retry opening file</button></div> : previewFile?.editable === false ? <FilePreview key={`${projectId}:${previewFile.path}:${previewFile.version}`} file={previewFile} projectId={projectId} /> : <FileEditor path={selectedFile} value={code} ready={editorReady} onChange={onCodeChange} onSave={onSave} />}</div>
      <section className="bottom-panel" id="forge-bottom-panel" hidden={!panelOpen}>
        <PanelResizeHandle edge="bottom" size={terminalHeight} onResize={setTerminalHeight} />
        <div className="bottom-tabs">
          {['Output', 'Quality', 'Security', 'Git & CI', 'Monitoring', 'Terminal'].map(tab =>
            <button className={bottomTab === tab ? 'active' : ''} onClick={() => setBottomTab(tab)} key={tab}>{tab}</button>)}
          <button className="close-panel" aria-label="Hide bottom panel" onClick={() => setPanelOpen(false)}><X size={14} /></button>
        </div>
        {bottomTab === 'Output' && <div className="terminal-lines">
          <p><span>[forge]</span> Local workspace ready.</p>
          <p><span>[context]</span> {selectedFile || 'No file selected'}</p>
          <div className="result-toolbar"><button onClick={() => void inspectProject()} disabled={isInspecting}>Inspect project</button><button onClick={() => void inspectManifest()} disabled={isLoadingManifest}>Project manifest</button></div>
          {workflow && <p><span>[workflow]</span> {workflow.status} · {workflow.nodes.join(' → ')}</p>}
          {projectManifest && <ProjectManifestSummary result={projectManifest} />}
          {workflowError && <p className="chat-error" role="alert">{workflowError}</p>}
        </div>}
        {bottomTab === 'Quality' && <div className="terminal-lines">
          <div className="result-toolbar"><button onClick={() => void runQualityScan()} disabled={isScanningQuality}>{isScanningQuality ? 'Scanning…' : 'Scan quality'}</button></div>
          {(qualityScan || workflowQuality) ? <QualitySummary result={(qualityScan || workflowQuality)!} onNavigate={navigateToFinding} /> : <p>Run a quality scan to see findings and source metrics.</p>}
        </div>}
        {bottomTab === 'Security' && <div className="terminal-lines">
          <div className="result-toolbar"><button onClick={() => void runSecurityAudit()} disabled={isAuditingSecurity}>{isAuditingSecurity ? 'Scanning…' : 'Security audit'}</button></div>
          {(securityAudit || workflowSecurity) ? <SecurityAuditSummary result={(securityAudit || workflowSecurity)!} /> : <p>Run a security audit to see sensitive files and findings.</p>}
        </div>}
        {bottomTab === 'Git & CI' && <div className="terminal-lines">
          <div className="result-toolbar">
            <button onClick={() => void runGitInspect('status')}>Git status</button>
            <button onClick={() => void runGitInspect('diff')}>Git diff</button>
            <button onClick={() => void runGitInspect('log')}>Git history</button>
            <button onClick={() => void runGitReview()} disabled={isReviewingGit}>AI review</button>
            <button onClick={() => void inspectProject('Git & CI')} disabled={isInspecting}>Discover checks</button>
            <button onClick={() => void runDeployPlan()} disabled={isLoadingDeployPlan}>Deploy plan</button>
          </div>
          {gitInspect && <GitInspectSummary result={gitInspect} />}
          {gitReview && <GitReviewSummary result={gitReview} onNavigate={navigateToFinding} />}
          {workflowChecks.length > 0 && <div className="workflow-output">
            <p><span>[local CI plan]</span> {workflowChecks.map(check => check.join(' ')).join(', ')}</p>
            <label>Check to run <select aria-label="Select CI check" value={Math.min(selectedCheckIndex, workflowChecks.length - 1)} onChange={event => setSelectedCheckIndex(Number(event.target.value))}>{workflowChecks.map((check, index) => <option value={index} key={check.join(' ') + index}>{check.join(' ')}</option>)}</select></label>
            <button type="button" onClick={() => void runApprovedCheck()} disabled={!ciCheckReadiness?.ready} title={!ciCheckReadiness?.ready ? `Docker sandbox unavailable: ${ciCheckReadiness?.reason || 'checking readiness'}` : undefined}>Run selected check with approval</button>
            {!ciCheckReadiness?.ready && <p>Docker sandbox {ciCheckImage}: {ciCheckReadiness?.reason || 'checking readiness'}</p>}
            {sandboxResult && <pre>{JSON.stringify(sandboxResult.result, null, 2)}</pre>}
          </div>}
          {deployPlan && <DeployPlanSummary result={deployPlan} ci={currentCI} test={selectedTestState?.status || null} />}
          <RemoteCIStatus workspacePath={backendWorkspacePath} onCurrentChange={setCurrentCI} />
        </div>}
        {bottomTab === 'Monitoring' && <div className="terminal-lines">
          <div className="result-toolbar">
            <button onClick={() => void refreshMetrics()} disabled={isLoadingMetrics}>Refresh metrics</button>
            <button onClick={() => void refreshAudit()} disabled={isLoadingAudit}>Refresh audit</button>
            <button onClick={() => void refreshModelStatus()} disabled={isLoadingModelStatus}>Model status</button>
            <button onClick={() => void refreshProjectReport()} disabled={isLoadingReport}>Project report</button>
          </div>
          {metrics && <MetricsSummaryView metrics={metrics} />}
          {auditSummary && <AuditTrailSummary summary={auditSummary} trajectories={trajectories} />}
          {modelStatus && <ModelStatusSummary result={modelStatus} />}
          {projectReport && <ProjectReportSummary result={projectReport} />}
        </div>}
        <IntegratedTerminal projectId={projectId} visible={panelOpen && bottomTab === 'Terminal'} />
      </section>
    </div>
    <aside className="copilot-panel" id="forge-assistant-panel" hidden={!assistantOpen}>
      <PanelResizeHandle edge="right" size={assistantWidth} onResize={setAssistantWidth} />
      <div className="copilot-heading">
        <span className="assistant-brand"><Sparkles size={17} /><strong>Forge</strong></span>
        <div className="assistant-header-actions">
          <details className="assistant-tools" ref={toolsMenu} onKeyDown={event => { if (event.key === 'Escape') { event.currentTarget.open = false; toolsMenu.current?.querySelector('summary')?.focus(); } }}>
            <summary><SlidersHorizontal size={15} /><span>Tools</span></summary>
            <div className="assistant-tools-menu">
              <div className="assistant-tools-title"><strong>Project tools</strong><small>Choose how Forge helps</small></div>
              <label className="assistant-agent-picker">Agent<select aria-label="Choose agent routing" value={agentMode} onChange={event => setAgentMode(event.target.value as 'auto' | AgentId)}>
                <option value="auto">Auto · Orchestrator</option>
                <option value="code-analysis">Code Analysis</option>
                <option value="code-review">Code Review</option>
                <option value="debugging">Debugging</option>
                <option value="test-generation">Test Generation</option>
                <option value="documentation">Documentation</option>
                <option value="devops">DevOps</option>
              </select></label>
              <button type="button" onClick={() => { toolsMenu.current?.removeAttribute('open'); void runSelectedAgent(); }} disabled={isRunningAgent || isSending || isProposing || loadingHistory || (!question.trim() && (!selectedFile || !code.trim()))}><Sparkles size={16} /><span><strong>{isRunningAgent ? 'Running…' : 'Run agent'}</strong><small>Analyze with the selected agent</small></span></button>
              <button type="button" onClick={() => { toolsMenu.current?.removeAttribute('open'); void runAgentTeamReview(); }} disabled={isRunningTeam || isRunningAgent || isSending || isProposing || loadingHistory || !selectedFile || !code.trim()}><ShieldCheck size={16} /><span><strong>{isRunningTeam ? 'Reviewing…' : 'Team review'}</strong><small>Review with multiple agents</small></span></button>
              <button type="button" onClick={() => { toolsMenu.current?.removeAttribute('open'); void proposeFileChanges(); }} disabled={isSending || isProposing || loadingHistory || !question.trim() || (Boolean(selectedFile) && (!editorReady || previewFile?.editable === false || saveStatus !== 'Saved'))}><Code2 size={16} /><span><strong>Propose file changes</strong><small>Prepare changes for your approval</small></span></button>
              <p>Tools use your message and the selected file.</p>
            </div>
          </details>
          <button type="button" className="assistant-new-chat" title="New conversation" aria-label="New conversation" onClick={onNewConversation}><Plus size={18} /></button>
        </div>
      </div>
      <div className="assistant-chat-switcher"><select dir="auto" aria-label="Choose conversation" value={conversationId} onChange={event => onSelectConversation(event.target.value)}>{conversations.map(row => <option key={row.id} value={row.id}>{row.title || 'New conversation'}</option>)}</select><ChevronDown size={14} aria-hidden="true" /></div>
      <KnowledgeBase key={conversationId} project={projectId} files={files} current={selectedFile} revision={messages.length} value={scope} change={next => { setScope(next); setIncludeFile(false); }} />
      {loadingHistory && <p role="status">Loading saved conversation…</p>}
      {historyError && <p role="alert" className="chat-error">{historyError}</p>}
      {hasOlder && <button onClick={() => void showOlder()}>Load older messages</button>}
      {analysisError && <button type="button" className="chat-retry-button" onClick={() => retryAnalysis.current?.()} disabled={isAnalyzing || loadingHistory}>Retry analysis</button>}
      {generationError && <button type="button" className="chat-retry-button" onClick={() => retryGeneration.current?.()} disabled={isGeneratingTests || isRunningAgent || isRunningTeam || loadingHistory}>Retry Qwen task</button>}
      {workflowError && retryWorkflow.current && <button type="button" className="chat-retry-button" onClick={() => retryWorkflow.current?.()} disabled={isInspecting || isReviewingGit || isInspectingGit || isScanningQuality || isLoadingMetrics || isLoadingReport || isAuditingSecurity || isLoadingDeployPlan || isLoadingModelStatus || isLoadingManifest}>Retry Forge action</button>}
      {unsaved.length > 0 && <button onClick={() => { void Promise.all(unsaved.map(persistMessage)).catch(reason => setError(String(reason))); }}>Retry saving {unsaved.length} unsaved messages</button>}
      {contextNotice && <p role="status" style={{ padding: '8px 16px', fontSize: 12 }}>{contextNotice}</p>}
      <ConnectorPanel conversationId={conversationId} selected={connectorCalls} onChange={setConnectorCalls} />
      <div className="copilot-body">{!loadingHistory && messages.length === 0 && <div className="chat-empty"><Sparkles size={20} /><span>How can I help?</span><p>Ask a question, plan a task, or request a change to your project.</p></div>}{messages.map((message, index) => <div className={message.role === 'user' ? 'chat-message user-message' : 'chat-message'} key={message.id || `${message.role}-${index}`}>{message.proposal ? <WorkspaceProposalMessage projectId={projectId} proposal={message.proposal} openFile={openFile} onApplied={onMessagesChanged} onOpenDiff={() => setActiveDiff(message.proposal!)} /> : message.analysis ? <AnalysisChatMessage analysis={message.analysis} sourceFile={message.sourceFile || ''} onNavigate={navigateToFinding} /> : message.generatedTests ? <TestGenerationChatMessage result={message.generatedTests} selectedFile={message.sourceFile || ''} code={message.sourceFile === selectedFile ? code : ''} initialWorkspace={workspacePath} onRunStateChange={message.id === latestGeneratedTest?.id ? state => setTestRunState(current => ({ ...current, [message.sourceFile || '']: state })) : undefined} /> : message.agentRun ? <AgentRunChatMessage run={message.agentRun} onPrepareChanges={() => void proposeFileChanges(`Prepare a safe proposal for the selected file based on this ${message.agentRun?.selected_agent} analysis:\n${message.content}`)} /> : message.agentTeam ? <AgentTeamChatMessage team={message.agentTeam} onPrepareChanges={() => void proposeFileChanges(`Prepare a safe proposal for the selected file based on this coordinated team review:\n${message.content}`)} /> : <ChatContent text={message.content} plain={message.role === 'user'} />}{message.retrieval && <SourceLinks data={message.retrieval} navigate={source => void openSource(source)} />}{message.role === 'assistant' && <MessageProvenance message={message} />}</div>)}{streamingReply && <div className="chat-message" aria-label="Streaming response"><ChatContent text={streamingReply} /></div>}{isSending && <p className="chat-loading" role="status">{streamingReply ? 'Qwen is responding…' : 'Qwen is thinking…'}</p>}{isProposing && <p className="chat-loading" role="status">Qwen is preparing file changes…</p>}{isRunningAgent && <p className="chat-loading" role="status">Forge is routing the task to an agent…</p>}{isRunningTeam && <p className="chat-loading" role="status">Forge is running the coordinated team…</p>}{isAnalyzing && <p className="chat-loading" role="status">Qwen is analyzing {selectedFile.split('/').pop()}…</p>}{isGeneratingTests && <p className="chat-loading" role="status">Qwen is writing tests for {selectedFile.split('/').pop()}…</p>}{error && <div className="chat-error" role="alert"><span>{error}</span>{question.trim() && question.trim().length <= 12000 && <button type="button" className="chat-retry-button" onClick={() => chatForm.current?.requestSubmit()} disabled={isSending || isProposing || loadingHistory}>Retry</button>}</div>}{analysisError && <p className="chat-error" role="alert">{analysisError}</p>}{generationError && <p className="chat-error" role="alert">{generationError}</p>}</div>
      <div className="copilot-compose">
        <form ref={chatForm} onSubmit={askAssistant}>
          <textarea dir="auto" rows={3} aria-label="Message Forge" placeholder="Ask Forge anything…" value={question} onChange={event => setQuestion(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }} disabled={isSending || isProposing || loadingHistory} />
          <div className="assistant-compose-actions">
            <label className={`assistant-file-toggle${includeFile ? ' active' : ''}`} title={selectedFile ? `Include ${selectedFile} in this conversation` : 'Select a text file to include it'}>
              <input type="checkbox" aria-label="Include selected file" checked={includeFile} onChange={event => { setScope(null); setIncludeFile(event.target.checked); }} disabled={isSending || isProposing || loadingHistory || (!includeFile && (!selectedFile || !editorReady || previewFile?.editable === false))} />
              <Paperclip size={14} /><span dir="auto">{includeFile ? selectedFile.split('/').pop() || 'Selected file' : 'Attach file'}</span>
            </label>
            <button type="submit" aria-label="Send to Forge" disabled={isSending || isProposing || loadingHistory || !question.trim()}><ArrowUp size={18} /></button>
          </div>
        </form>
        <small><span className="assistant-local-dot" /><span>{model}</span><span>·</span><span>Local & private</span></small>
      </div>
    </aside>
  </div>;
}

function MessageProvenance({ message }: { message: Message }) {
  const models = message.agentTeam?.results.map(result => `${result.agent_id}: ${result.model}`)
    || [message.agentRun?.result.model || message.analysis?.model || message.generatedTests?.model || message.model].filter((value): value is string => Boolean(value));
  return <small className="message-provenance">{models.length ? models.map(label => `${label} · adapter ${label.includes('+ LoRA ') ? 'applied' : 'base / none'}`).join(' | ') : 'Model and adapter metadata unavailable for this saved answer'}</small>;
}

function CentralProposalPreview({ projectId, proposal, onClose }: { projectId: string; proposal: WorkspaceProposal; onClose: () => void }) {
  const [previews, setPreviews] = useState<Record<string, { content: string; stale: boolean }> | null>(null);
  const [error, setError] = useState('');
  const proposalKey = JSON.stringify(proposal.changes);
  useEffect(() => {
    let cancelled = false;
    setPreviews(null); setError('');
    Promise.all(proposal.changes.map(async change => {
      if (change.expected_version === null) return [change.path, { content: '', stale: false }] as const;
      const current = await getFile(projectId, change.path);
      return [change.path, { content: current.content, stale: current.version !== change.expected_version }] as const;
    })).then(rows => { if (!cancelled) setPreviews(Object.fromEntries(rows)); })
      .catch(reason => { if (!cancelled) setError(reason instanceof Error ? reason.message : 'Could not load the original file.'); });
    return () => { cancelled = true; };
  }, [projectId, proposalKey]);
  return <section className="central-proposal-preview" aria-label="Proposal diff in editor">
    <header><div><strong>Review proposed changes</strong><span>{proposal.summary}</span></div><button type="button" onClick={onClose}>Back to editor</button></header>
    {!previews && !error && <p>Loading file versions…</p>}
    {error && <p role="alert">{error}</p>}
    {previews && proposal.changes.map(change => <div key={change.path}>
      <ProposalDiff path={change.path} before={previews[change.path]?.content || ''} after={change.content} isNew={change.expected_version === null} />
      {previews[change.path]?.stale && <p role="alert">This file changed after the proposal was created. Request a new proposal.</p>}
    </div>)}
    <p>Use Apply or Cancel in the Forge proposal card after reviewing the diff.</p>
  </section>;
}

function WorkspaceProposalMessage({ projectId, proposal, openFile, onApplied, onOpenDiff }: { projectId: string; proposal: WorkspaceProposal; openFile: (path: string) => void; onApplied: () => void; onOpenDiff: () => void }) {
  const [applied, setApplied] = useState(Boolean(proposal.applied));
  const [busy, setBusy] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const [error, setError] = useState('');
  const [previews, setPreviews] = useState<Record<string, { content: string; stale: boolean }> | null>(null);
  const proposalKey = JSON.stringify(proposal.changes);
  useEffect(() => {
    let cancelled = false;
    setPreviews(null);
    Promise.all(proposal.changes.map(async change => {
      if (change.expected_version === null) return [change.path, { content: '', stale: false }] as const;
      const current = await getFile(projectId, change.path);
      return [change.path, { content: current.content, stale: current.version !== change.expected_version }] as const;
    })).then(rows => { if (!cancelled) setPreviews(Object.fromEntries(rows)); })
      .catch(reason => { if (!cancelled) setError(reason instanceof Error ? reason.message : 'Could not load the original file for review.'); });
    return () => { cancelled = true; };
  }, [projectId, proposalKey]);
  const stale = proposal.changes.some(change => previews?.[change.path]?.stale);
  const apply = async () => {
    if (busy || applied || dismissed || !previews || stale || !(await confirmAction('Apply the reviewed changes to the project?', 'Apply changes'))) return;
    setBusy(true); setError('');
    try {
      await applyProposal(projectId, proposal);
      setApplied(true);
      onApplied();
      if (proposal.changes[0]) openFile(proposal.changes[0].path);
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Forge could not apply the changes.'); }
    finally { setBusy(false); }
  };
  return <div className="workspace-proposal">
    <strong>{proposal.summary}</strong>
    {dismissed ? <p>Proposal cancelled. No files were changed.</p> : <>
      {!previews && !error && <p>Loading original files for review…</p>}
      {previews && proposal.changes.map(change => <ProposalDiff key={change.path} path={change.path} before={previews[change.path]?.content || ''} after={change.content} isNew={change.expected_version === null} />)}
      {stale && !applied && <p className="chat-error" role="alert">A file changed since this proposal was prepared. Request a new proposal before applying it.</p>}
      {proposal.changes.length > 0 && <div className="proposal-actions">
        <button type="button" onClick={onOpenDiff}>Open diff in editor</button>
        <button type="button" className="copy-tests-button" onClick={() => void apply()} disabled={busy || applied || !previews || stale}>{applied ? 'Changes applied' : busy ? 'Applying…' : 'Apply changes'}</button>
        {!applied && <button type="button" onClick={() => setDismissed(true)} disabled={busy}>Cancel</button>}
      </div>}
      {proposal.changes.length === 0 && <p>No file changes proposed.</p>}
    </>}
    {error && <p className="chat-error" role="alert">{error}</p>}
  </div>;
}

function AgentRunChatMessage({ run, onPrepareChanges }: { run: AgentWorkflowResponse; onPrepareChanges: () => void }) {
  return <div className="agent-run-message">
    <div className="analysis-chat-header"><span><Sparkles size={12} /> {run.selected_agent}</span><small>{run.result.status}</small></div>
    <p className="agent-run-steps">{run.steps.join(' → ')}</p>
    <SafetyFlags flags={run.result.safety_flags} />
    <pre>{run.result.result}</pre>
    <small className="agent-run-usage">{run.result.model} · {run.result.usage.prompt_tokens} input / {run.result.usage.completion_tokens} output tokens</small>
    {run.result.status === 'truncated' ? <p className="chat-error" role="alert">The response was incomplete. Request the agent again before preparing changes.</p> : <button type="button" className="copy-tests-button" onClick={onPrepareChanges}>Prepare file proposal</button>}
  </div>;
}

function AgentTeamChatMessage({ team, onPrepareChanges }: { team: AgentTeamResponse; onPrepareChanges: () => void }) {
  return <div className="agent-run-message">
    <div className="analysis-chat-header"><span><Sparkles size={12} /> Coordinated team</span><small>{team.status}</small></div>
    {team.results.map((result) => <details key={result.agent_id} open><summary>{result.agent_id} · {result.status} · {result.model}</summary><SafetyFlags flags={result.safety_flags} /><pre>{result.result}</pre></details>)}
    <small className="agent-run-usage">{team.total_usage.prompt_tokens} input / {team.total_usage.completion_tokens} output tokens</small>
    {team.status === 'completed' && team.results.every(result => result.status === 'completed') ? <button type="button" className="copy-tests-button" onClick={onPrepareChanges}>Prepare file proposal</button> : <p className="chat-error" role="alert">The team response is incomplete. Run the review again before preparing changes.</p>}
  </div>;
}

function AnalysisChatMessage({ analysis, sourceFile, onNavigate }: { analysis: AnalysisResponse; sourceFile: string; onNavigate: (path: string, line: number) => void }) {
  return <div className="analysis-chat-message">
    <div className="analysis-chat-header"><span><Sparkles size={12} /> AI code analysis</span><small>{analysis.model} · {analysis.findings.length} finding{analysis.findings.length === 1 ? '' : 's'}</small></div>
    <p className="analysis-chat-summary">{analysis.summary}</p>
    {analysis.findings.length > 0 ? <div className="analysis-chat-findings">{analysis.findings.map((finding, index) => <article className={`analysis-chat-finding ${finding.severity}`} key={`${finding.title}-${index}`}>
      <div className="analysis-chat-meta"><span>{finding.severity}</span>{sourceFile && finding.line && <button type="button" onClick={() => onNavigate(sourceFile, finding.line!)}>{sourceFile}:{finding.line} · Open line</button>}</div>
      <strong>{finding.title}</strong>
      <p>{finding.explanation}</p>
      <pre>{finding.suggestion}</pre>
    </article>)}</div> : <p className="analysis-chat-empty">The model returned no findings for this file.</p>}
  </div>;
}

function SecurityAuditSummary({ result }: { result: SecurityAuditResult }) {
  return <div className="workflow-output">
    <p><span>[security]</span> {result.files_checked} files checked · {result.sensitive_files.length} sensitive filenames · {result.quality_findings.length} quality findings</p>
    <p><span>[severity]</span> high={result.summary.quality_high || 0}, medium={result.summary.quality_medium || 0}, low={result.summary.quality_low || 0}</p>
    {result.sensitive_files.map(file => <p key={file.path}><span>[{file.severity}]</span> {file.path} — {file.reason}</p>)}
    {result.quality_findings.map((finding, index) => <p key={`${finding.path}-${index}`}><span>[{finding.severity}]</span> {finding.path}:{finding.line || '?'} — {finding.title}: {finding.detail}. {finding.suggestion}</p>)}
    {!result.sensitive_files.length && !result.quality_findings.length && <p>No findings in scanned files.</p>}
  </div>;
}

function DeployPlanSummary({ result, ci, test }: { result: DeployPlanResult; ci: CurrentCIResult | null; test: WorkflowStep['status'] | null }) {
  const verifiedCI = ci?.remote?.binding_status === 'matched' && ci.remote.conclusion === 'success';
  return <div className="workflow-output">
    <p><span>[deploy plan only]</span> targets={result.targets.join(', ') || 'none'} · approval required · nothing deployed</p>
    <p><span>[test gate]</span> {test === 'done' ? 'Latest generated test for selected file passed' : test === 'failed' ? 'Latest generated test failed' : test === 'running' ? 'Test running' : 'No passing generated test shown for selected file'}</p>
    <p><span>[remote CI gate]</span> {verifiedCI ? `Successful GitHub CI verified for ${ci?.commit_sha?.slice(0, 12)}` : 'No successful GitHub CI verified for the checked commit'}</p>
    <ol><li>Review the generated test result and local checks.</li><li>Refresh and verify remote CI for the exact commit.</li><li>Review the proposed commands and warnings below.</li><li>Request human approval before any build, push or publish action.</li></ol>
    <p><span>[checks]</span> {result.checks.map(check => check.join(' ')).join(', ') || 'none'}</p>
    {!result.proposed_commands.length && <p><span>[commands]</span> No deployment commands proposed for this project.</p>}
    {result.proposed_commands.map(command => <p key={command.join(' ')}><span>[proposed]</span> {command.join(' ')}</p>)}
    {result.warnings.map(warning => <p key={warning}><span>[warning]</span> {warning}</p>)}
  </div>;
}

function SafetyFlags({ flags }: { flags?: string[] }) {
  if (!flags?.length) return null;
  return <p className="chat-error" role="alert">Destructive command detected ({flags.join(', ')}). Forge does not run it; check the paths before using it.</p>;
}

function ModelStatusSummary({ result }: { result: ModelStatus }) {
  const adapters = result.lora_adapters ?? [];
  return <div className="workflow-output"><p><span>[model]</span> {result.status} · {result.provider} · {result.local_only ? 'local only' : 'remote'}</p><p><span>[models]</span> {result.models.join(', ') || 'none'}</p>
    <p><span>[lora]</span> {adapters.length ? adapters.map((adapter) => adapter.file).join(', ') + ' · applied to: ' + ((result.adapter_agents ?? []).join(', ') || 'no agent') : 'none (base model only)'}</p>
    {result.error && <p><span>[error]</span> {result.error}</p>}</div>;
}

function ProjectManifestSummary({ result }: { result: ProjectManifest }) {
  const symbols = result.files.reduce((total, file) => total + file.symbols.length, 0);
  return <div className="workflow-output"><p><span>[manifest]</span> {result.files_scanned} files · {result.workspace_path}{result.truncated ? ' · truncated' : ''}</p><p><span>[languages]</span> {Object.entries(result.languages).map(([name, count]) => `${name}=${count}`).join(', ') || 'none'}</p><p><span>[project]</span> configs={result.config_files.length} · tests={result.test_files.length} · symbols={symbols}</p><p><span>[frameworks]</span> {result.frameworks.map((item) => item.name).join(', ') || 'none'}</p><p><span>[dependencies]</span> {result.dependencies.slice(0, 8).map((item) => item.name).join(', ') || 'none'}</p>{result.warnings.length > 0 && <p><span>[warnings]</span> {result.warnings.join('; ')}</p>}</div>;
}

function parseReviewSections(text: string) {
  const sections: Record<string, string[]> = { verdict: [], findings: [], tests: [] };
  let section = 'verdict';
  for (const line of text.split(/\r?\n/)) {
    const heading = line.match(/^\s*(?:#{1,4}\s*)?(?:\*\*)?(Verdict|Findings|Tests(?: to add)?):?(?:\*\*)?\s*(.*)$/i);
    if (heading) { section = heading[1].toLowerCase().startsWith('tests') ? 'tests' : heading[1].toLowerCase(); if (heading[2]) sections[section].push(heading[2]); continue; }
    if (/^\s*(?:[-*]|\d+[.)])\s+Finding\s*:/i.test(line) && section === 'verdict') section = 'findings';
    if (/^\s*Next step\s*:/i.test(line) && section === 'findings') section = 'tests';
    sections[section].push(line);
  }
  const findings = sections.findings.join('\n').split(/(?=^(?:[-*]|\d+[.)])\s+)/m)
    .map(item => item.replace(/^(?:[-*]|\d+[.)])\s+/, '').trim())
    .filter(item => item && !/^(?:Finding\s*:\s*)?(?:none|no issues?(?: found)?\.?|n\/a)$/i.test(item));
  return { verdict: sections.verdict.join('\n').trim(), findings, tests: sections.tests.join('\n').trim() };
}

function GitReviewSummary({ result, onNavigate }: { result: GitReviewResult; onNavigate: (path: string, line: number) => void }) {
  const review = result.review;
  const parsed = review ? parseReviewSections(review.result) : null;
  return <section className="workflow-output git-review-summary">
    <p><span>[git-review]</span> {result.status} · {result.workspace_path}</p>
    {result.git_status && <details><summary>Git status</summary><pre>{result.git_status}</pre></details>}
    {result.warnings.map(warning => <p key={warning}><span>[warning]</span> {warning}</p>)}
    {result.status === 'no_changes' && <p>No tracked changes to review.</p>}
    {review && parsed && <>
      <p><span>[code-review]</span> {review.status} · {review.model}</p>
      {review.status === 'truncated' && <p className="chat-error" role="alert">The model response was incomplete. Run Review again before acting on it.</p>}
      {parsed.verdict && <p className="git-review-verdict">{parsed.verdict.replace(/^\*\*Verdict:?\*\*\s*/i, '')}</p>}
      {parsed.findings.length > 0 && <div className="analysis-chat-findings">{parsed.findings.map((finding, index) => {
        const location = finding.match(/(?:^|[\s`(])([\w./-]+\.[\w]+):(\d+)\b/);
        const severity = finding.match(/\b(high|medium|low|critical)\b/i)?.[1]?.toLowerCase();
        const verifiedLocation = location && (result.changed_lines?.[location[1]] || []).includes(Number(location[2]));
        const onlyChangedLine = location && result.changed_lines?.[location[1]]?.length === 1 ? result.changed_lines[location[1]][0] : null;
        return <article className={`analysis-chat-finding ${severity || ''}`} key={index}>
          <div className="analysis-chat-meta"><span>{severity || 'AI finding'}</span>{verifiedLocation ? <button type="button" onClick={() => onNavigate(location![1], Number(location![2]))}>{location![1]}:{location![2]} · Open line</button> : location && <><span>{location[1]}:{location[2]} · AI line not verified</span>{onlyChangedLine && <button type="button" onClick={() => onNavigate(location[1], onlyChangedLine)}>Open changed line {onlyChangedLine}</button>}</>}</div>
          <p>{finding}</p>
        </article>;
      })}</div>}
      {parsed.tests && <details><summary>Tests to add · AI suggestions</summary><p>Check expected values against the behavior you want to preserve.</p><pre>{parsed.tests}</pre></details>}
      {!parsed.findings.length && <p>No actionable findings were returned by the model. Review the diff yourself before accepting the change.</p>}
      {!parsed.verdict && !parsed.findings.length && !parsed.tests && <pre>{review.result}</pre>}
      <SafetyFlags flags={review.safety_flags} />
    </>}
  </section>;
}

function GitInspectSummary({ result }: { result: GitInspectResult }) {
  return <section className="workflow-output"><p><span>[git/{result.operation}]</span> {result.status} · {result.workspace_path} · {result.duration_ms} ms</p><pre>{result.output || result.error || 'No output.'}</pre></section>;
}

function ProjectReportSummary({ result }: { result: ProjectReport }) {
  const telemetry = result.telemetry;
  const benchmarks = result.benchmarks;
  const securitySmoke = result.artifacts.security_smoke as { status?: string; checks?: number } | undefined;
  return <div className="workflow-output"><p><span>[report]</span> generated={result.generated_at}</p><p><span>[telemetry]</span> events={String(telemetry.events ?? 0)} · success={String(telemetry.success_rate ?? 'n/a')}</p><p><span>[benchmark]</span> comparison={String(benchmarks.comparison_available ?? false)}</p><p><span>[security]</span> smoke={securitySmoke?.status ?? 'not reported'} · checks={String(securitySmoke?.checks ?? 0)}</p><p><span>[verification]</span> training_touched={String(result.verification.training_touched ?? 'unknown')} · browser_used={String(result.verification.browser_used ?? 'unknown')}</p></div>;
}

function MetricsSummaryView({ metrics }: { metrics: MetricsSummary }) {
  const summarize = (items: Record<string, { success_rate: number; average_latency_ms: number }> | undefined) => Object.entries(items || {}).map(([key, value]) => `${key}=${Math.round(value.success_rate * 100)}%/${value.average_latency_ms}ms`).join(', ') || 'none';
  const measured = (value: number | null | undefined, unit: string) => value == null ? 'unavailable' : `${value.toFixed(2)} ${unit}`;
  return <div className="workflow-output">
    <p><span>[metrics]</span> events={metrics.events} · success={metrics.success_rate === undefined ? 'n/a' : `${Math.round(metrics.success_rate * 100)}%`} · average latency={metrics.average_latency_ms} ms</p>
    <p><span>[tokens]</span> input={metrics.prompt_tokens} · output={metrics.completion_tokens}</p>
    <p><span>[status]</span> {Object.entries(metrics.by_status).map(([key, value]) => `${key}=${value}`).join(', ') || 'none'}</p>
    {metrics.timing_summary && <p><span>[generation]</span> model first content={measured(metrics.timing_summary.average_ttft_ms, 'ms')} · first safe API delta={measured(metrics.timing_summary.average_visible_ttft_ms, 'ms')} · decode={measured(metrics.timing_summary.average_tokens_per_second, 'tokens/s')} · rounds={metrics.timing_summary.observed_generation_rounds}</p>}
    {Object.entries(metrics.phase_timings || {}).map(([phase, value]) => <p key={phase}><span>[{phase}]</span> {value.average_ms.toFixed(1)} ms average · {value.count} spans · {value.failed} failed</p>)}
    {metrics.phase_scope && <p>{metrics.phase_scope}</p>}
    {metrics.by_kind_detail && <p><span>[kinds]</span> {summarize(metrics.by_kind_detail)}</p>}
    <p><span>[routes]</span> {summarize(metrics.by_route)}</p><p><span>[agents]</span> {summarize(metrics.by_agent)}</p><p><span>[tools]</span> {summarize(metrics.by_tool)}</p>
    {metrics.experiment_manifest && <p><span>[verified artifact]</span> model={metrics.experiment_manifest.model_version || 'unavailable — model path not verified'} · prompt={metrics.experiment_manifest.prompt_version || 'unavailable'} · data={metrics.experiment_manifest.dataset_version || 'unavailable — no manifest configured'} · quantization={metrics.experiment_manifest.quantization || 'unavailable'}</p>}
    {(metrics.latest_tasks || []).map(task => <details key={task.trace_id}><summary>Task {task.trace_id.slice(0, 8)} · {task.status} · {task.duration_ms.toFixed(1)} ms</summary>
      <p>Trace ID: {task.trace_id}</p>
      <p>Peak process RSS: {(task.resources.processes || []).map(p => `${(p.peak_rss_bytes / 1024 ** 2).toFixed(1)} MiB`).join(', ') || 'unavailable'}</p>
      <p>Energy: {task.resources.energy?.available ? `${task.resources.energy.kwh} kWh (GPU device only, not whole host)` : `unavailable — ${task.resources.energy?.reason || 'sensor unavailable'}`}</p>
      <p>GPU energy coverage: {(task.resources.energy?.coverage || []).map(device => `${device.uuid}: ${(device.fraction * 100).toFixed(1)}% of task time`).join(', ') || 'unavailable'}; missing devices/intervals are not extrapolated.</p>
      <p>Cost: {task.cost.available ? `${task.cost.total} ${task.cost.currency}` : `unavailable — ${task.cost.missing_inputs?.join(', ') || task.cost.reason || 'missing pricing inputs'}`}</p>
      {!task.cost.available && task.cost.subtotal != null && <p>Measured/configured subtotal only: {task.cost.subtotal} {task.cost.currency}; not a full task total.</p>}
    </details>)}
  </div>;
}

function AuditTrailSummary({ summary, trajectories }: { summary: AuditSummary; trajectories: TrajectoryResult | null }) {
  return <section className="workflow-output">
    <h3>Audit and agent trajectory</h3>
    <p>{summary.events} audited operations · last event {summary.last_event_at || 'unavailable'}</p>
    <p>Operations: {Object.entries(summary.by_operation).map(([name, count]) => `${name} ${count}`).join(' · ') || 'none'}</p>
    <p>Outcomes: {Object.entries(summary.by_status).map(([name, count]) => `${name} ${count}`).join(' · ') || 'none'}</p>
    <p>Latest trace events ({trajectories?.window || 'no window'}):</p>
    <div className="forge-audit-events">
      {(trajectories?.events || []).map((event, index) => <div key={`${event.trace_id}-${event.timestamp}-${index}`}>
        <time>{event.timestamp}</time><strong>{event.stage}</strong><span>{event.status}</span>
        {event.agent_id && <span>agent {event.agent_id}</span>}{event.tool_name && <span>tool {event.tool_name}</span>}
        {typeof event.approved === 'boolean' && <span>approved {String(event.approved)}</span>}
        {event.trace_id && <code title={event.trace_id}>trace {event.trace_id.slice(0, 8)}</code>}
      </div>)}
      {!trajectories?.events.length && <p>No trace events recorded yet.</p>}
    </div>
  </section>;
}

function TestGenerationChatMessage({ result, selectedFile, code, initialWorkspace, onRunStateChange }: { result: TestGenerationResponse; selectedFile: string; code: string; initialWorkspace: string; onRunStateChange?: (state: { status: WorkflowStep['status']; ready: boolean; reason?: string }) => void }) {
  const [copied, setCopied] = useState(false);
  const [workspacePath, setWorkspacePath] = useState(initialWorkspace);
  const [testPath, setTestPath] = useState(() => generatedTestDefaults(selectedFile).testPath);
  const [withCoverage, setWithCoverage] = useState(true);
  const [isValidating, setIsValidating] = useState(false);
  const [validation, setValidation] = useState<GeneratedTestValidationResponse | null>(null);
  const [validationError, setValidationError] = useState('');
  const [failureAnalysis, setFailureAnalysis] = useState<FailureAnalysisResponse | null>(null);
  const [isAnalyzingFailure, setIsAnalyzingFailure] = useState(false);
  const retryFailureAnalysis = useRef<(() => void) | null>(null);
  const [expectedEdit, setExpectedEdit] = useState('');
  const [replacementEdit, setReplacementEdit] = useState('');
  const [editResult, setEditResult] = useState<FileEditResponse | null>(null);
  const [isApplyingEdit, setIsApplyingEdit] = useState(false);
  const [dockerReadiness, setDockerReadiness] = useState<{ ready: boolean; reason?: string; image?: string } | null>(null);
  const [readinessError, setReadinessError] = useState('');
  const sandboxImage = generatedTestRunner(testPath) === 'npm' ? 'forge-sandbox-node:latest' : 'forge-sandbox-python:latest';
  const refreshReadiness = async () => {
    setReadinessError('');
    try {
      const readiness = await getDockerReadiness(sandboxImage);
      setDockerReadiness(readiness);
      onRunStateChange?.({ status: 'ready', ready: readiness.ready, reason: readiness.ready ? undefined : readiness.reason === 'sandbox_image_missing' ? `${sandboxImage} is missing. Build sandbox images first.` : readiness.reason });
    } catch (reason) {
      setDockerReadiness(null);
      const message = reason instanceof Error ? reason.message : 'Docker readiness is unavailable.';
      setReadinessError(message);
      onRunStateChange?.({ status: 'ready', ready: false, reason: message });
    }
  };
  useEffect(() => { void refreshReadiness(); }, [sandboxImage]);

  async function copyTests() {
    await navigator.clipboard.writeText(result.test_code);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1600);
  }

  async function validateTest() {
    if (isValidating) return;
    if (!dockerReadiness?.ready) { await refreshReadiness(); return; }
    if (!(await confirmAction(`Run generated test in ${workspacePath}/${testPath}?`, 'Run test'))) return;
    setValidationError('');
    setIsValidating(true);
    onRunStateChange?.({ status: 'running', ready: true });
    try {
      const outcome = await validateGeneratedTest({ workspace_path: workspacePath, test_path: testPath, test_code: result.test_code, runner: generatedTestRunner(testPath), coverage: withCoverage, approved: true });
      setValidation(outcome);
      onRunStateChange?.({ status: outcome.status === 'completed' ? 'done' : 'failed', ready: true });
      setFailureAnalysis(null);
    } catch (reason) {
      setValidationError(reason instanceof Error ? reason.message : 'Generated test validation was rejected.');
      onRunStateChange?.({ status: 'failed', ready: true });
    } finally {
      setIsValidating(false);
    }
  }

  async function analyzeFailure() {
    if (!validation || isAnalyzingFailure || validation.status === 'completed') return;
    retryFailureAnalysis.current = () => { void analyzeFailure(); };
    setIsAnalyzingFailure(true);
    setValidationError('');
    try {
      setFailureAnalysis(await analyzeTestFailure({
        failure_details: validation.failure_details?.length ? validation.failure_details : ['The test runner failed without a structured failure identifier.'],
        stdout: validation.stdout,
        stderr: validation.stderr,
        command: validation.command,
        file_path: selectedFile,
        file_content: code,
      }));
    } catch (reason) {
      setValidationError(reason instanceof Error ? reason.message : 'Forge could not analyze the test failure.');
    } finally {
      setIsAnalyzingFailure(false);
    }
  }

  async function applyExactEdit() {
    if (!selectedFile || !expectedEdit || !replacementEdit || isApplyingEdit) return;
    if (!(await confirmAction(`Apply one exact replacement to ${workspacePath}/${selectedFile}, then re-run ${testPath}?`, 'Apply and rerun'))) return;
    setIsApplyingEdit(true);
    setValidationError('');
    onRunStateChange?.({ status: 'running', ready: true });
    try {
      const { edit, validation: rerun } = await applyFileEditAndRevalidate(
        { workspace_path: workspacePath, file_path: selectedFile, expected_text: expectedEdit, replacement_text: replacementEdit, approved: true },
        { workspace_path: workspacePath, test_path: testPath, test_code: result.test_code, runner: generatedTestRunner(testPath), coverage: withCoverage, approved: true },
      );
      setEditResult(edit);
      setValidation(rerun);
      onRunStateChange?.({ status: rerun.status === 'completed' ? 'done' : 'failed', ready: true });
      setFailureAnalysis(null);
      if (edit.status === 'applied') {
        setExpectedEdit('');
        setReplacementEdit('');
      }
    } catch (reason) {
      setValidationError(reason instanceof Error ? reason.message : 'Forge could not apply the edit and re-run the test.');
      onRunStateChange?.({ status: 'failed', ready: true });
    } finally {
      setIsApplyingEdit(false);
    }
  }

  return <div className="test-generation-message" data-source-file={selectedFile}>
    {validationError && retryFailureAnalysis.current && <button type="button" className="copy-tests-button" onClick={() => retryFailureAnalysis.current?.()} disabled={isAnalyzingFailure}>Retry failure analysis</button>}
    <div className="analysis-chat-header"><span><Sparkles size={12} /> Generated tests</span><small>Review before running</small></div>
    <p className="analysis-chat-summary">{result.explanation}</p>
    <pre>{result.test_code}</pre>
    <button type="button" className="copy-tests-button" onClick={copyTests}><Copy size={12} /> {copied ? 'Copied' : 'Copy test code'}</button>
    <div className="generated-test-runner">
      <label>Backend workspace <input value={workspacePath} onChange={(event) => setWorkspacePath(event.target.value)} /></label>
      <label>Test path <input value={testPath} onChange={(event) => setTestPath(event.target.value)} /></label>
      <label><input type="checkbox" checked={withCoverage} onChange={(event) => setWithCoverage(event.target.checked)} /> Collect coverage</label>
      <p role="status">Docker sandbox: {dockerReadiness?.ready ? `ready (${sandboxImage})` : dockerReadiness?.reason === 'sandbox_image_missing' ? `${sandboxImage} is missing. Build sandbox images first.` : dockerReadiness?.reason || readinessError || 'Checking…'} <button type="button" onClick={() => void refreshReadiness()}>Refresh</button></p>
      <button type="button" className="copy-tests-button" onClick={validateTest} disabled={isValidating || !dockerReadiness?.ready || !workspacePath.trim() || !testPath.trim()}>{isValidating ? 'Running…' : 'Run generated test'}</button>
      {validation && <div className="test-validation-result">
        <p role="status"><strong>{validation.status}</strong> · exit {validation.exit_code ?? 'n/a'} · {validation.duration_ms} ms · {Object.entries(validation.test_summary || {}).map(([key, value]) => `${key} ${value}`).join(' · ') || 'No test counts reported'}</p>
        {withCoverage && <p>Coverage: {coverageFromOutput(validation.stdout + '\n' + validation.stderr) || 'unavailable in runner output'}</p>}
        {(validation.failure_details || []).length > 0 && <p>Failures: {validation.failure_details?.join(' · ')}</p>}
        <details><summary>Runner output</summary><pre>{validation.stdout || 'No standard output.'}</pre>{validation.stderr && <pre>{validation.stderr}</pre>}</details>
        {validation.status !== 'completed' && <button type="button" className="copy-tests-button" onClick={analyzeFailure} disabled={isAnalyzingFailure}>{isAnalyzingFailure ? 'Analyzing failure…' : 'Explain failure'}</button>}
        {failureAnalysis && <div className="workflow-output"><p><span>[failure]</span> confidence={failureAnalysis.confidence} · {failureAnalysis.summary}</p><p><span>[causes]</span> {failureAnalysis.likely_causes.join(' · ')}</p>{failureAnalysis.next_steps.map((step, index) => <p key={`${step}-${index}`}><span>[next]</span> {step}</p>)}</div>}
        <details className="generated-test-runner"><summary>Apply exact file edit</summary><label>Expected text<textarea value={expectedEdit} onChange={event => setExpectedEdit(event.target.value)} /></label><label>Replacement text<textarea value={replacementEdit} onChange={event => setReplacementEdit(event.target.value)} /></label><button type="button" className="copy-tests-button" onClick={applyExactEdit} disabled={isApplyingEdit || !expectedEdit || !replacementEdit}>{isApplyingEdit ? 'Applying & re-running…' : 'Apply approved edit & re-run'}</button>{editResult && <p role="status"><span>[edit]</span> {editResult.status} · {editResult.message}</p>}</details>
      </div>}
      {validationError && <p className="chat-error" role="alert">{validationError}</p>}
    </div>
  </div>;
}
