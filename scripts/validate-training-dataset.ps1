[CmdletBinding()]
param(
    [string]$TrainingDirectory = (Join-Path (Split-Path -Parent $PSScriptRoot) 'training')
)

$ErrorActionPreference = 'Stop'
$requiredRoles = @('system', 'user', 'assistant')
$total = 0

foreach ($fileName in @('train.jsonl', 'validation.jsonl')) {
    $path = Join-Path $TrainingDirectory $fileName
    if (-not (Test-Path -LiteralPath $path)) { throw "Dataset split was not found: $path" }
    $lineNumber = 0
    foreach ($line in Get-Content -LiteralPath $path) {
        $lineNumber++
        if ([string]::IsNullOrWhiteSpace($line)) { continue }
        try { $row = $line | ConvertFrom-Json } catch { throw "$fileName line $lineNumber is not valid JSON: $($_.Exception.Message)" }
        $roles = @($row.messages | ForEach-Object { $_.role })
        if ($roles.Count -ne 3 -or ($roles -join ',') -ne ($requiredRoles -join ',')) { throw "$fileName line $lineNumber must contain system, user, assistant in that order." }
        foreach ($message in $row.messages) {
            if ([string]::IsNullOrWhiteSpace($message.content)) { throw "$fileName line $lineNumber contains an empty message." }
        }
        $total++
    }
}

if ($total -ne 8) { throw "Expected 8 dataset rows, found $total." }
Write-Host "Training dataset is valid: $total rows across train and validation." -ForegroundColor Green
