import asyncio
import json
import logging
import time
import uuid
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / '.env')
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.llm_client import LLMUnavailableError, analyze_failure, analyze_file, complete_chat, generate_tests, stream_chat, chat_events
from app.agent_service import run_agent
from app.agents import AgentRequest, AgentResult, AgentTeamRequest, AgentTeamResult, agent_catalog, run_agent_team
from app.agent_workflow import AgentWorkflowRequest, AgentWorkflowResponse, run_agent_workflow
from app.git_ci import CIPlanRequest, CIPlanResult, GitInspectRequest, GitInspectResult, GitReviewRequest, GitReviewResult, build_ci_plan, build_git_review_context, changed_lines_from_diff, inspect_git
from app.remote_ci import CurrentCIRequest, CurrentCIResult, RemoteCIRequest, RemoteCIResult, inspect_current_ci, inspect_remote_ci
from app.research_evidence import read_research_evidence
from app.generated_tests import GeneratedTestRequest, GeneratedTestResult, run_generated_test
from app.docker_sandbox import DockerSandboxRequest, docker_policy, docker_readiness, run_docker_sandbox_async
from app.sandbox import SandboxRequest, SandboxResult, record_rejected_request, run_sandbox, sandbox_policy
from app.tools import ToolApprovalRequired, ToolCallRequest, call_tool, tool_catalog
from app.source_connectors import source_connector_status
from app.database_connector import database_connector_status
from app.quality import QualityScanRequest, QualityScanResult, scan_quality
from app.security_audit import SecurityAuditRequest, SecurityAuditResult, audit_security
from app.deploy import DeployPlanRequest, DeployPlanResult, build_deploy_plan
from app.model_status import ModelStatus, model_status
from app.project_manifest import ProjectManifest, ProjectManifestRequest, build_manifest
from app.file_edits import FileEditRequest, FileEditResult, apply_file_edit
from app.telemetry import metrics_summary
from app.observability import TrajectoryMiddleware, current_trace_id, read_trajectories, read_task_reports
from app.context_selection import ContextSelectionRequest, ContextSelectionResult, select_context
from app.benchmark_compare import compare_reports
from app.project_report import build_project_report
import app.sandbox as sandbox
from app.workflow import run_inspection_workflow
from app.schemas import AnalysisRequest, AnalysisResponse, ChatRequest, ChatResponse, FailureAnalysisRequest, FailureAnalysisResponse, TestGenerationRequest, TestGenerationResponse
from app.errors import SafeAPIError, handle_http_error, handle_safe_error, handle_unexpected_error, handle_validation_error
from app.audit import audit_summary
from app.training_readiness import TrainingReadiness, build_training_readiness
from app.workspace_api import router as workspace_router, local_request


app = FastAPI(title="Forge Local API", version="0.1.0")
app.include_router(workspace_router)


@app.get('/api/research/evidence/{slug}')
def research_evidence(slug: str):
    return read_research_evidence(slug)
request_logger = logging.getLogger("forge.request")
app.add_exception_handler(SafeAPIError, handle_safe_error)
app.add_exception_handler(HTTPException, handle_http_error)
app.add_exception_handler(RequestValidationError, handle_validation_error)
app.add_exception_handler(Exception, handle_unexpected_error)


class BenchmarkComparisonRequest(BaseModel):
    before: dict[str, Any]
    after: dict[str, Any]


@app.middleware("http")
async def log_request(request, call_next):
    request_id = current_trace_id() or uuid.uuid4().hex
    request.state.request_id = request_id
    started = time.perf_counter()
    try:
        response = await call_next(request)
        status_code = response.status_code
    except Exception as error:
        status_code = 500
        response = await handle_unexpected_error(request, error)
    finally:
        request_logger.info(json.dumps({
            "event": "http_request",
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": status_code,
            "duration_ms": round((time.perf_counter() - started) * 1000),
        }, ensure_ascii=False))
    response.headers["X-Forge-Request-ID"] = request_id
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.add_middleware(TrajectoryMiddleware)


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/model/status", response_model=ModelStatus)
async def get_model_status() -> ModelStatus:
    return await asyncio.to_thread(model_status)


@app.get("/api/metrics/summary")
async def get_metrics_summary() -> dict[str, object]:
    return metrics_summary()


@app.get('/api/metrics/trajectories')
async def get_trajectories(trace_id: str | None = None, limit: int = 200):
    try:
        return read_trajectories(trace_id, limit)
    except ValueError as error:
        raise SafeAPIError(422, 'invalid_trace_id', 'Invalid trajectory selector.') from error


@app.get('/api/metrics/tasks')
async def get_task_metrics(limit: int = 20):
    return read_task_reports(limit)


@app.get("/api/audit/summary")
async def get_audit_summary() -> dict[str, object]:
    return audit_summary()


@app.get("/api/project/report")
async def get_project_report() -> dict[str, Any]:
    return await asyncio.to_thread(build_project_report, sandbox.PROJECT_ROOT, metrics_summary())


@app.get("/api/training/readiness", response_model=TrainingReadiness)
async def get_training_readiness() -> TrainingReadiness:
    return await asyncio.to_thread(build_training_readiness, sandbox.PROJECT_ROOT)


@app.post("/api/benchmarks/compare")
async def compare_benchmark_reports(request: BenchmarkComparisonRequest) -> dict[str, Any]:
    if len(json.dumps(request.model_dump(), ensure_ascii=False)) > 2_000_000:
        raise HTTPException(status_code=413, detail="Benchmark reports exceed the request size limit")
    try:
        return compare_reports(request.before, request.after)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/project/manifest", response_model=ProjectManifest)
async def project_manifest(request: ProjectManifestRequest) -> ProjectManifest:
    try:
        return await asyncio.to_thread(build_manifest, request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/context/select", response_model=ContextSelectionResult)
async def select_project_context(request: ContextSelectionRequest) -> ContextSelectionResult:
    return await asyncio.to_thread(select_context, request)


@app.get("/api/agents")
async def agents() -> list[dict[str, str]]:
    return agent_catalog()


@app.get("/api/sandbox/policy")
async def get_sandbox_policy() -> dict[str, object]:
    return sandbox_policy()


@app.get("/api/sandbox/docker/policy")
async def get_docker_sandbox_policy() -> dict[str, object]:
    return docker_policy()


@app.get("/api/sandbox/docker/readiness")
async def get_docker_sandbox_readiness(image: str | None = None) -> dict[str, object]:
    return await asyncio.to_thread(docker_readiness, image)


@app.post("/api/sandbox/docker/run", response_model=SandboxResult)
async def run_docker_sandbox_command(request: DockerSandboxRequest) -> SandboxResult:
    if not request.approved:
        raise HTTPException(status_code=409, detail="Human approval is required for Docker Sandbox execution")
    return await run_docker_sandbox_async(request)


@app.post("/api/sandbox/run", response_model=SandboxResult)
async def run_sandbox_command(request: SandboxRequest) -> SandboxResult:
    if not request.approved:
        reason = "Human approval is required for Sandbox execution"
        record_rejected_request(request, reason)
        raise HTTPException(status_code=409, detail=reason)
    return await run_sandbox(request)


@app.post("/api/git/inspect", response_model=GitInspectResult)
async def inspect_git_workspace(request: GitInspectRequest) -> GitInspectResult:
    try:
        return await asyncio.to_thread(inspect_git, request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/ci/plan", response_model=CIPlanResult)
async def create_ci_plan(request: CIPlanRequest) -> CIPlanResult:
    try:
        return await asyncio.to_thread(build_ci_plan, request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post('/api/ci/status', response_model=RemoteCIResult)
async def remote_ci_status(request: RemoteCIRequest) -> RemoteCIResult:
    return await inspect_remote_ci(request)


@app.post('/api/ci/current', response_model=CurrentCIResult)
async def current_ci_status(request: CurrentCIRequest) -> CurrentCIResult:
    try:
        return await inspect_current_ci(request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/git/review", response_model=GitReviewResult)
async def review_git_workspace(request: GitReviewRequest) -> GitReviewResult:
    try:
        context = await asyncio.to_thread(build_git_review_context, request.workspace_path)
        if not context.available:
            return GitReviewResult(
                status="git_unavailable",
                workspace_path=request.workspace_path,
                git_available=False,
                warnings=context.warnings,
            )
        if not context.diff.strip():
            return GitReviewResult(
                status="no_changes",
                workspace_path=request.workspace_path,
                git_available=True,
                git_status=context.status,
                warnings=context.warnings,
            )
        agent_request = AgentRequest(
            agent_id="code-review",
            task=request.task,
            diff=context.diff,
            context=f"Git status (untrusted metadata):\n{context.status[:10_000]}",
        )
        review = AgentResult.model_validate(await run_agent(agent_request))
        return GitReviewResult(
            status="completed",
            workspace_path=request.workspace_path,
            git_available=True,
            git_status=context.status,
            warnings=context.warnings,
            changed_lines=changed_lines_from_diff(context.diff),
            review=review,
        )
    except LLMUnavailableError as error:
        raise SafeAPIError(error.status_code, error.code, str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/quality/scan", response_model=QualityScanResult)
async def scan_project_quality(request: QualityScanRequest) -> QualityScanResult:
    try:
        return await asyncio.to_thread(scan_quality, request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/security/audit", response_model=SecurityAuditResult)
async def audit_project_security(request: SecurityAuditRequest) -> SecurityAuditResult:
    try:
        return await asyncio.to_thread(audit_security, request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/deploy/plan", response_model=DeployPlanResult)
async def create_deploy_plan(request: DeployPlanRequest) -> DeployPlanResult:
    try:
        return await asyncio.to_thread(build_deploy_plan, request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.get("/api/tools")
async def tools() -> list[dict[str, object]]:
    return tool_catalog()


@app.get("/api/connectors")
async def connectors():
    return {"sources": (await asyncio.to_thread(source_connector_status)).model_dump(),
            "database": database_connector_status().model_dump(),
            "mcp": {"transport": "stdio", "scope": "fixed-local-server", "default_read_only": True},
            "status_scope": "Configuration only, not proof of a successful read or network connectivity."}


@app.post("/api/tools/call")
async def call_registered_tool(request: ToolCallRequest) -> dict[str, object]:
    try:
        return await call_tool(request)
    except ToolApprovalRequired as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail="Invalid tool arguments") from error


@app.post("/api/workflows/inspect")
async def inspect_workflow(request: CIPlanRequest) -> dict[str, object]:
    try:
        return await asyncio.to_thread(run_inspection_workflow, request.workspace_path)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/agents/run", response_model=AgentResult)
async def run_registered_agent(request: AgentRequest) -> AgentResult:
    try:
        result = await run_agent(request)
        return AgentResult.model_validate(result)
    except LLMUnavailableError as error:
        raise SafeAPIError(error.status_code, error.code, str(error)) from error


@app.post("/api/agents/team", response_model=AgentTeamResult)
async def run_agent_team_route(request: AgentTeamRequest) -> AgentTeamResult:
    try:
        return await run_agent_team(request)
    except LLMUnavailableError as error:
        raise SafeAPIError(error.status_code, error.code, str(error)) from error


@app.post("/api/workflows/agent", response_model=AgentWorkflowResponse)
async def run_agent_workflow_route(request: AgentWorkflowRequest, http_request: Request) -> AgentWorkflowResponse:
    if request.rag:
        local_request(http_request)
    try:
        return await run_agent_workflow(request)
    except LLMUnavailableError as error:
        raise SafeAPIError(error.status_code, error.code, str(error)) from error


@app.post("/api/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    try:
        result = await complete_chat(request)
        return ChatResponse.model_validate(result)
    except LLMUnavailableError as error:
        raise SafeAPIError(error.status_code, error.code, str(error)) from error


@app.post('/api/chat/stream')
async def chat_stream(request: ChatRequest):
    return StreamingResponse(chat_events(stream_chat(request)), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@app.post("/api/analyze", response_model=AnalysisResponse)
async def analyze(request: AnalysisRequest) -> AnalysisResponse:
    try:
        result = await analyze_file(request)
        return AnalysisResponse.model_validate(result)
    except LLMUnavailableError as error:
        raise SafeAPIError(error.status_code, error.code, str(error)) from error


@app.post("/api/tests/generate", response_model=TestGenerationResponse)
async def generate(request: TestGenerationRequest) -> TestGenerationResponse:
    try:
        result = await generate_tests(request)
        return TestGenerationResponse.model_validate(result)
    except LLMUnavailableError as error:
        raise SafeAPIError(error.status_code, error.code, str(error)) from error


@app.post("/api/tests/validate", response_model=GeneratedTestResult)
async def validate_generated_test(request: GeneratedTestRequest) -> GeneratedTestResult:
    if not request.approved:
        raise HTTPException(status_code=409, detail="Human approval is required to run generated tests")
    try:
        return await run_generated_test(request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/tests/analyze-failure", response_model=FailureAnalysisResponse)
async def analyze_test_failure(request: FailureAnalysisRequest) -> FailureAnalysisResponse:
    try:
        result = await analyze_failure(request)
        return FailureAnalysisResponse.model_validate(result)
    except LLMUnavailableError as error:
        raise SafeAPIError(error.status_code, error.code, str(error)) from error


@app.post("/api/files/edit", response_model=FileEditResult)
async def edit_file(request: FileEditRequest) -> FileEditResult:
    if not request.approved:
        raise HTTPException(status_code=409, detail="Human approval is required for file edits")
    try:
        return await asyncio.to_thread(apply_file_edit, request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
