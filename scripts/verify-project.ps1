[CmdletBinding()]
param(
    [switch]$SkipApi,
    [switch]$Coverage,
    [switch]$RequireDocker,
    [switch]$TrainingData,
    [switch]$TrainingGate
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$backendPath = Join-Path $projectRoot 'backend'
$frontendPath = Join-Path $projectRoot 'frontend'

function Invoke-Checked {
    param(
        [string]$Label,
        [string]$FilePath,
        [string[]]$Arguments,
        [string]$WorkingDirectory
    )

    Write-Host "[CHECK] $Label" -ForegroundColor Cyan
    Push-Location $WorkingDirectory
    try {
        & $FilePath @Arguments
        if ($LASTEXITCODE -ne 0) {
            throw "$Label failed with exit code $LASTEXITCODE."
        }
    }
    finally {
        Pop-Location
    }
}

$pythonFiles = @(Get-ChildItem (Join-Path $backendPath 'app') -Filter '*.py' -File | ForEach-Object { $_.FullName })
Invoke-Checked -Label 'Python compilation' -FilePath 'python' -Arguments (@('-m', 'py_compile') + $pythonFiles) -WorkingDirectory $projectRoot
Invoke-Checked -Label 'Backend tests' -FilePath 'python' -Arguments (@('-m', 'pytest', 'backend/tests', '-q')) -WorkingDirectory $projectRoot
Invoke-Checked -Label 'Security policy smoke checks' -FilePath 'python' -Arguments @('scripts/security-smoke.py', '--output', 'benchmarks/results/security-smoke.json') -WorkingDirectory $projectRoot
Invoke-Checked -Label 'Deterministic performance smoke' -FilePath 'python' -Arguments @('scripts/performance-smoke.py', '--output', 'benchmarks/results/performance-smoke.json') -WorkingDirectory $projectRoot
Invoke-Checked -Label 'Documentation integrity' -FilePath 'python' -Arguments @('scripts/check-doc-links.py') -WorkingDirectory $projectRoot
Invoke-Checked -Label 'Platform release readiness' -FilePath 'python' -Arguments @('scripts/release-readiness.py') -WorkingDirectory $projectRoot

if ($TrainingData) {
    Write-Host '[CHECK] Starter training format' -ForegroundColor Cyan
    & (Join-Path $projectRoot 'scripts/validate-training-dataset.ps1') -TrainingDirectory (Join-Path $projectRoot 'training')
    if ($LASTEXITCODE -ne 0) { throw "Starter training format failed with exit code $LASTEXITCODE." }
    Invoke-Checked -Label 'Real training corpus verification' -FilePath 'python' -Arguments @('training/verify_real_corpus.py') -WorkingDirectory $projectRoot
}

if ($TrainingGate) {
    $manifestPath = Join-Path $projectRoot 'datasets/final-clean-2/manifest.json'
    Invoke-Checked -Label 'License review gate' -FilePath 'python' -Arguments @('training/validate_license_review.py', $manifestPath) -WorkingDirectory $projectRoot
    Invoke-Checked -Label 'Final training gate' -FilePath 'python' -Arguments @('training/validate_training_gate.py', $manifestPath) -WorkingDirectory $projectRoot
}

Push-Location $frontendPath
try {
    if ($Coverage) {
        Invoke-Checked -Label 'Frontend tests with coverage' -FilePath 'npm.cmd' -Arguments @('run', 'test:coverage') -WorkingDirectory $frontendPath
    }
    else {
        Invoke-Checked -Label 'Frontend tests' -FilePath 'npm.cmd' -Arguments @('test', '--', '--run') -WorkingDirectory $frontendPath
    }
    Invoke-Checked -Label 'Frontend production build' -FilePath 'npm.cmd' -Arguments @('run', 'build') -WorkingDirectory $frontendPath
}
finally {
    Pop-Location
}

if (-not $SkipApi) {
    Write-Host '[CHECK] API health and capability endpoints' -ForegroundColor Cyan
    $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -Method Get -TimeoutSec 8
    if ($health.status -ne 'ok') { throw 'API health did not return status=ok.' }

    $agents = @(Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/agents' -Method Get -TimeoutSec 8 | ForEach-Object { $_ })
    if ($agents.Count -ne 6) { throw "Expected 6 agents, found $($agents.Count)." }

    $tools = @(Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/tools' -Method Get -TimeoutSec 8 | ForEach-Object { $_ })
    $toolNames = @($tools | ForEach-Object { $_.name })
    foreach ($requiredTool in @('git.inspect', 'ci.plan', 'quality.scan', 'security.audit', 'deploy.plan', 'project.manifest', 'context.select', 'audit.summary', 'sandbox.run', 'file.edit')) {
        if ($requiredTool -notin $toolNames) { throw "Required tool is missing: $requiredTool" }
    }

    $metrics = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/metrics/summary' -Method Get -TimeoutSec 8
    foreach ($requiredMetric in @('events', 'by_kind', 'by_status', 'experiment_manifest')) {
        if ($null -eq $metrics.$requiredMetric) { throw "Metrics field is missing: $requiredMetric" }
    }

    $projectReport = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/project/report' -Method Get -TimeoutSec 8
    foreach ($requiredReportField in @('generated_at', 'artifacts', 'benchmarks', 'telemetry', 'verification')) {
        if ($null -eq $projectReport.$requiredReportField) { throw "Project report field is missing: $requiredReportField" }
    }
    if ($projectReport.artifacts.security_smoke.status -ne 'passed') { throw 'Project report must include a passed security smoke result.' }
    if ($projectReport.verification.training_touched -ne $false) { throw 'Project report must not claim that verification touched training.' }

    $modelStatus = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/model/status' -Method Get -TimeoutSec 8
    foreach ($requiredModelField in @('status', 'models', 'local_only')) {
        if ($null -eq $modelStatus.$requiredModelField) { throw "Model status field is missing: $requiredModelField" }
    }

    $policy = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/sandbox/policy' -Method Get -TimeoutSec 8
    if ($policy.shell -ne $false) { throw 'Sandbox shell policy is not disabled.' }

    $docker = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/sandbox/docker/readiness' -Method Get -TimeoutSec 8
    if ($RequireDocker -and $docker.ready -ne $true) {
        throw "Docker Sandbox is not ready: $($docker.reason)"
    }
    Write-Host "[INFO] Docker Sandbox ready: $($docker.ready)$(if ($docker.reason) { " ($($docker.reason))" })" -ForegroundColor Yellow
}

Write-Host 'PASS: Forge project verification completed.' -ForegroundColor Green
