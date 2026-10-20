[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Path
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$backendPath = Join-Path $projectRoot 'backend'

if (-not (Test-Path -LiteralPath $Path)) {
    throw "Model export path was not found: $Path"
}
$resolvedPath = (Resolve-Path -LiteralPath $Path).Path

Push-Location $backendPath
try {
    $json = & python -m app.model_artifact $resolvedPath | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "Model artifact inspection failed with exit code $LASTEXITCODE."
    }
    $report = $json | ConvertFrom-Json
    $report | ConvertTo-Json -Depth 8
    if ($report.ready_for_llama_server -ne $true) {
        throw "Model export is not ready for llama-server: $($report.artifact_type)"
    }
}
finally {
    Pop-Location
}
