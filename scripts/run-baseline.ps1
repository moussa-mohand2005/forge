[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$TasksPath = (Join-Path (Split-Path -Parent $PSScriptRoot) 'benchmarks\baseline_tasks.json'),
    [string]$ApiBaseUrl = 'http://127.0.0.1:8000',
    [string]$OutputPath = ''
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot

if (-not (Test-Path -LiteralPath $TasksPath)) {
    throw "Baseline task file was not found: $TasksPath"
}

$tasks = Get-Content -LiteralPath $TasksPath -Raw | ConvertFrom-Json
if (-not $tasks -or $tasks.Count -eq 0) {
    throw 'Baseline task file contains no tasks.'
}

if ([string]::IsNullOrWhiteSpace($OutputPath)) {
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $OutputPath = Join-Path $projectRoot "benchmarks\results\baseline-$stamp.json"
}

if ($WhatIfPreference) {
    Write-Output "[WHATIF] Would run $($tasks.Count) baseline tasks against $ApiBaseUrl"
    foreach ($task in $tasks) {
        Write-Output "[WHATIF] $($task.id) -> $($task.endpoint) -> $($task.file)"
    }
    Write-Output "[WHATIF] Would write results to $OutputPath"
    return
}

$outputDirectory = Split-Path -Parent $OutputPath
New-Item -ItemType Directory -Force -Path $outputDirectory | Out-Null
$results = @()

foreach ($task in $tasks) {
    $absoluteFile = Join-Path $projectRoot $task.file
    if (-not (Test-Path -LiteralPath $absoluteFile)) {
        throw "Baseline source file was not found: $absoluteFile"
    }

    $content = [System.IO.File]::ReadAllText($absoluteFile)
    $hasher = [System.Security.Cryptography.SHA256]::Create()
    try {
        $sourceHash = ([BitConverter]::ToString($hasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($content)))).Replace('-', '').ToLowerInvariant()
    } finally { $hasher.Dispose() }
    $body = if ($task.endpoint -eq '/api/chat') {
        @{ message = $task.prompt; file_path = $task.file; file_content = $content }
    } else {
        @{ file_path = $task.file; file_content = $content }
    }
    $jsonBody = $body | ConvertTo-Json -Depth 5
    $stopwatch = [System.Diagnostics.Stopwatch]::StartNew()

    try {
        $response = Invoke-RestMethod -Uri "$ApiBaseUrl$($task.endpoint)" -Method Post -ContentType 'application/json' -Body $jsonBody
        $stopwatch.Stop()
        $observed = if ($task.endpoint -eq '/api/chat') { $response.answer } elseif ($task.endpoint -eq '/api/analyze') { $response | ConvertTo-Json -Depth 8 } else { $response | ConvertTo-Json -Depth 8 }
        $missingSignals = @($task.expected_signals | Where-Object { $observed -notmatch [regex]::Escape($_) })
        $evaluationInput = @{ task = $task; response = $response } | ConvertTo-Json -Depth 20
        $evaluationFile = Join-Path ([System.IO.Path]::GetTempPath()) ("forge-evaluation-" + [Guid]::NewGuid().ToString('N') + '.json')
        try {
            [System.IO.File]::WriteAllText($evaluationFile, $evaluationInput, [System.Text.UTF8Encoding]::new($false))
            $evaluationJson = & python (Join-Path $PSScriptRoot 'evaluate-response.py') --input-file $evaluationFile
            if ($LASTEXITCODE -ne 0) { throw 'The quality evaluator failed. No success verdict was recorded.' }
            $evaluation = $evaluationJson | ConvertFrom-Json
        } finally {
            Remove-Item -LiteralPath $evaluationFile -Force -ErrorAction SilentlyContinue
        }
        $status = $evaluation.status
        $results += [ordered]@{
            id = $task.id
            category = $task.category
            file = $task.file
            endpoint = $task.endpoint
            status = $status
            evaluation = $evaluation
            source_sha256 = $sourceHash
            request = $body
            duration_ms = $stopwatch.ElapsedMilliseconds
            expected_signals = @($task.expected_signals)
            missing_signals = $missingSignals
            response = $response
        }
        Write-Host "[$status] $($task.id) - $($stopwatch.ElapsedMilliseconds) ms" -ForegroundColor $(if ($status -eq 'pass') { 'Green' } else { 'Yellow' })
    } catch {
        $stopwatch.Stop()
        $results += [ordered]@{
            id = $task.id
            category = $task.category
            file = $task.file
            endpoint = $task.endpoint
            status = 'error'
            duration_ms = $stopwatch.ElapsedMilliseconds
            expected_signals = @($task.expected_signals)
            missing_signals = @($task.expected_signals)
            error = $_.Exception.Message
        }
        Write-Host "[ERROR] $($task.id): $($_.Exception.Message)" -ForegroundColor Red
    }
}

$report = [ordered]@{
    evaluator_version = '2-output-contract-and-explicit-rubric'
    quality_note = 'Keyword signals are diagnostic only. Unexecuted tests and explanations require review. Pass applies only to an explicit clean-file rubric until executable evaluation is available.'
    created_at = (Get-Date).ToUniversalTime().ToString('o')
    api_base_url = $ApiBaseUrl
    task_count = $tasks.Count
    results = $results
}
$reportJson = $report | ConvertTo-Json -Depth 6
[System.IO.File]::WriteAllText($OutputPath, $reportJson, [System.Text.UTF8Encoding]::new($false))
Write-Host "Baseline report written to $OutputPath" -ForegroundColor Cyan
