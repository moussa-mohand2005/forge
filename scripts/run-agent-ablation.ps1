[CmdletBinding(SupportsShouldProcess)]
param(
    [ValidateRange(1, 100)]
    [int]$SampleSize = 3,
    [string]$ApiBaseUrl = 'http://127.0.0.1:8000',
    [string]$Agents = '',
    [string]$TeamAgents = 'code-analysis,code-review,debugging',
    [string]$OutputDirectory = ''
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot

if ([string]::IsNullOrWhiteSpace($OutputDirectory)) {
    $OutputDirectory = Join-Path $projectRoot ('benchmarks\results\ablation-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
} elseif (-not [System.IO.Path]::IsPathRooted($OutputDirectory)) {
    $OutputDirectory = Join-Path $projectRoot $OutputDirectory
}

$singleReport = Join-Path $OutputDirectory 'single-agent.json'
$teamReport = Join-Path $OutputDirectory 'multi-agent.json'
$comparisonReport = Join-Path $OutputDirectory 'comparison.json'
$common = @('--sample-size', $SampleSize, '--base-url', $ApiBaseUrl, '--output')
$agentArgs = if ([string]::IsNullOrWhiteSpace($Agents)) { @() } else { @('--agents', $Agents) }

if ($WhatIfPreference) {
    Write-Output "[WHATIF] single: python backend\benchmark_real.py --run --mode single $($common -join ' ') $($singleReport)"
    Write-Output "[WHATIF] team: python backend\benchmark_real.py --run --mode team $($common -join ' ') $($teamReport) --team-agents $TeamAgents"
    Write-Output "[WHATIF] compare: python backend\compare_benchmarks.py $singleReport $teamReport --output $comparisonReport"
    return
}

New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null

function Invoke-Benchmark {
    param([string[]]$Arguments, [string]$Label)
    if (-not $PSCmdlet.ShouldProcess($Label, 'run benchmark')) { return }
    & python @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Label failed with exit code $LASTEXITCODE." }
}

Invoke-Benchmark -Label 'single-agent benchmark' -Arguments (@('backend/benchmark_real.py', '--run', '--mode', 'single') + $common + @($singleReport) + $agentArgs)
Invoke-Benchmark -Label 'multi-agent benchmark' -Arguments (@('backend/benchmark_real.py', '--run', '--mode', 'team') + $common + @($teamReport, '--team-agents', $TeamAgents) + $agentArgs)
Invoke-Benchmark -Label 'single-vs-team comparison' -Arguments @('backend/compare_benchmarks.py', $singleReport, $teamReport, '--output', $comparisonReport)

Write-Output "Ablation reports written to $OutputDirectory"
