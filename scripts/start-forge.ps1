[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$ModelPath = 'C:\Users\LENOVO\Models\Qwen2.5-Coder-7B-Instruct\qwen2.5-coder-7b-instruct-q4_k_m.gguf',
    [string]$LlamaServerPath = 'C:\Users\LENOVO\Tools\llama.cpp\b10999\llama-server.exe',
    # Optional fine-tuned LoRA (GGUF). Loaded without being applied; the backend applies it per agent
    # (backend/app/model_adapters.py). Leave empty to run the base model only.
    [string]$LoraPath = '',
    # Python with backend/requirements.txt installed; default: first existing project venv.
    [string]$PythonPath = '',
    [ValidateRange(512, 32768)]
    [int]$ContextSize = 8192,
    [ValidateRange(1, 64)]
    [int]$Threads = 8,
    [switch]$LowMemory
)

$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent $PSScriptRoot
$backendPath = Join-Path $projectRoot 'backend'
$frontendPath = Join-Path $projectRoot 'frontend'
# Backend interpreter: -PythonPath, else the first project venv that exists.
if ($PythonPath) {
    $pythonPath = $PythonPath
} else {
    $pythonPath = @('.venv-pipelines', '.venv-section4', '.venv', 'venv') |
        ForEach-Object { Join-Path $projectRoot "$_\Scripts\python.exe" } |
        Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (-not $pythonPath) { $pythonPath = Join-Path $projectRoot '.venv-pipelines\Scripts\python.exe' }
}

function Test-ListeningPort {
    param([int]$Port)

    return $null -ne (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue | Select-Object -First 1)
}

function Test-HealthyEndpoint {
    param([string]$Url)

    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -Method Get -TimeoutSec 3
        return $response.StatusCode -ge 200 -and $response.StatusCode -lt 400
    } catch {
        return $false
    }
}

function Wait-ForPort {
    param(
        [int]$Port,
        [string]$Label,
        [int]$TimeoutSeconds = 45
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-ListeningPort -Port $Port) {
            Write-Host "[READY] $Label is listening on port $Port" -ForegroundColor Green
            return
        }
        Start-Sleep -Seconds 1
    }

    throw "$Label did not start on port $Port within $TimeoutSeconds seconds."
}

function Wait-ForHealth {
    param(
        [string]$Url,
        [string]$Label,
        [int]$TimeoutSeconds = 30
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-HealthyEndpoint -Url $Url) {
            Write-Host "[HEALTHY] $Label responded at $Url" -ForegroundColor Green
            return
        }
        Start-Sleep -Seconds 1
    }

    throw "$Label is listening but did not respond healthy at $Url within $TimeoutSeconds seconds. Restart the stale service and retry."
}

function Start-ForgeService {
    param(
        [string]$Label,
        [int]$Port,
        [string]$FilePath,
        [string[]]$Arguments,
        [string]$WorkingDirectory,
        [string]$HealthUrl = '',
        [int]$HealthTimeoutSeconds = 30
    )

    if ($WhatIfPreference) {
        $displayArguments = if ($Arguments.Count -gt 0) { $Arguments -join ' ' } else { '<default>' }
        Write-Output "[WHATIF] $Label would start on port $Port with args: $displayArguments"
        return
    }

    if (Test-ListeningPort -Port $Port) {
        if ($HealthUrl -and -not (Test-HealthyEndpoint -Url $HealthUrl)) {
            throw "$Label is already listening on port $Port but is not healthy at $HealthUrl. Restart the stale service and retry."
        }
        Write-Host "[RUNNING] $Label already uses port $Port" -ForegroundColor Yellow
        return
    }

    if (-not $PSCmdlet.ShouldProcess($Label, "start on port $Port")) {
        return
    }

    $process = Start-Process -FilePath $FilePath -ArgumentList $Arguments -WorkingDirectory $WorkingDirectory -WindowStyle Hidden -PassThru
    Write-Host "[STARTED] $Label (PID $($process.Id))" -ForegroundColor Cyan
    Wait-ForPort -Port $Port -Label $Label
    if ($HealthUrl) {
        Wait-ForHealth -Url $HealthUrl -Label $Label -TimeoutSeconds $HealthTimeoutSeconds
    }
}

$llamaArguments = @('-m', $ModelPath, '-c', $ContextSize, '-t', $Threads, '--host', '127.0.0.1', '--port', '8080')
if ($LowMemory) {
    $llamaArguments += @('--no-repack', '--cache-ram', '0', '--parallel', '1')
}
if ($LoraPath) {
    $llamaArguments += @('--lora', $LoraPath, '--lora-init-without-apply')
}

if ($WhatIfPreference) {
    Start-ForgeService -Label 'Qwen / llama-server' -Port 8080 -FilePath $LlamaServerPath -Arguments $llamaArguments -WorkingDirectory $projectRoot -HealthUrl 'http://127.0.0.1:8080/health'
    Start-ForgeService -Label 'Forge API' -Port 8000 -FilePath $pythonPath -Arguments @() -WorkingDirectory $backendPath -HealthUrl 'http://127.0.0.1:8000/api/health'
    Start-ForgeService -Label 'Forge frontend' -Port 5173 -FilePath 'npm.cmd' -Arguments @() -WorkingDirectory $frontendPath -HealthUrl 'http://127.0.0.1:5173/'
    return
}

$requiredPaths = @($LlamaServerPath, $ModelPath, $backendPath, $frontendPath, $pythonPath)
if ($LoraPath) { $requiredPaths += $LoraPath }
foreach ($path in $requiredPaths) {
    if (-not (Test-Path -LiteralPath $path)) {
        throw "Required path was not found: $path"
    }
}

if ($null -eq (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    throw 'npm.cmd was not found on PATH.'
}

Write-Host 'Starting Forge local services...' -ForegroundColor White
Start-ForgeService -Label 'Qwen / llama-server' -Port 8080 -FilePath $LlamaServerPath -Arguments $llamaArguments -WorkingDirectory $projectRoot -HealthUrl 'http://127.0.0.1:8080/health' -HealthTimeoutSeconds 90
$env:FORGE_MODEL_PATH = (Resolve-Path -LiteralPath $ModelPath).Path
$env:FORGE_LORA_PATH = if ($LoraPath) { (Resolve-Path -LiteralPath $LoraPath).Path } else { '' }
if ($LoraPath) {
    # llama-server b10999 still applies a loaded adapter to requests without a `lora` field,
    # so set its global scale to 0 (base model by default; the backend opts in per agent).
    Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8080/lora-adapters' -ContentType 'application/json' -Body '[{"id": 0, "scale": 0.0}]' | Out-Null
    Write-Host "[LORA] $LoraPath loaded; global scale 0, applied per agent by the backend" -ForegroundColor Cyan
}
$forgeModelListener = Get-NetTCPConnection -State Listen -LocalPort 8080 -ErrorAction SilentlyContinue | Select-Object -First 1
if ($forgeModelListener) { $env:FORGE_MODEL_SERVER_PID = [string]$forgeModelListener.OwningProcess }
# The backend independently verifies the PID's model argument and listener;
# a configured path alone is not evidence of the model actually being served.
Start-ForgeService -Label 'Forge API' -Port 8000 -FilePath $pythonPath -Arguments @('-m', 'uvicorn', 'app.main:app', '--reload', '--reload-dir', 'app', '--host', '127.0.0.1', '--port', '8000') -WorkingDirectory $backendPath -HealthUrl 'http://127.0.0.1:8000/api/health'
Start-ForgeService -Label 'Forge frontend' -Port 5173 -FilePath 'npm.cmd' -Arguments @('run', 'dev', '--', '--port', '5173') -WorkingDirectory $frontendPath -HealthUrl 'http://127.0.0.1:5173/'

Write-Host ''
Write-Host 'Forge is ready:' -ForegroundColor Green
Write-Host '  Frontend: http://127.0.0.1:5173'
Write-Host '  API:      http://127.0.0.1:8000/api/health'
Write-Host '  Qwen:     http://127.0.0.1:8080/health'
