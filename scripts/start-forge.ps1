[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$ModelPath = 'C:\Users\LENOVO\Models\Qwen2.5-Coder-7B-Instruct\qwen2.5-coder-7b-instruct-q4_k_m.gguf',
    [string]$LlamaServerPath = 'C:\Users\LENOVO\Tools\llama.cpp\b10999\llama-server.exe',
    [ValidateRange(512, 32768)]
    [int]$ContextSize = 8192,
    [ValidateRange(1, 64)]
    [int]$Threads = 8
)

$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent $PSScriptRoot
$backendPath = Join-Path $projectRoot 'backend'
$frontendPath = Join-Path $projectRoot 'frontend'
$pythonPath = Join-Path $projectRoot '.venv-pipelines\Scripts\python.exe'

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
        [string]$HealthUrl = ''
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
        Wait-ForHealth -Url $HealthUrl -Label $Label
    }
}

if ($WhatIfPreference) {
    Start-ForgeService -Label 'Qwen / llama-server' -Port 8080 -FilePath $LlamaServerPath -Arguments @('-m', $ModelPath, '-c', $ContextSize, '-t', $Threads, '--host', '127.0.0.1', '--port', '8080') -WorkingDirectory $projectRoot -HealthUrl 'http://127.0.0.1:8080/health'
    Start-ForgeService -Label 'Forge API' -Port 8000 -FilePath $pythonPath -Arguments @() -WorkingDirectory $backendPath -HealthUrl 'http://127.0.0.1:8000/api/health'
    Start-ForgeService -Label 'Forge frontend' -Port 5173 -FilePath 'npm.cmd' -Arguments @() -WorkingDirectory $frontendPath -HealthUrl 'http://127.0.0.1:5173/'
    return
}

foreach ($path in @($LlamaServerPath, $ModelPath, $backendPath, $frontendPath, $pythonPath)) {
    if (-not (Test-Path -LiteralPath $path)) {
        throw "Required path was not found: $path"
    }
}

if ($null -eq (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    throw 'npm.cmd was not found on PATH.'
}

Write-Host 'Starting Forge local services...' -ForegroundColor White
Start-ForgeService -Label 'Qwen / llama-server' -Port 8080 -FilePath $LlamaServerPath -Arguments @('-m', $ModelPath, '-c', $ContextSize, '-t', $Threads, '--host', '127.0.0.1', '--port', '8080') -WorkingDirectory $projectRoot -HealthUrl 'http://127.0.0.1:8080/health'
$env:FORGE_MODEL_PATH = (Resolve-Path -LiteralPath $ModelPath).Path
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
