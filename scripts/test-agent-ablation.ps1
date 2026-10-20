$ErrorActionPreference = 'Stop'

$scriptPath = Join-Path $PSScriptRoot 'run-agent-ablation.ps1'
$output = & $scriptPath -WhatIf -SampleSize 2 -OutputDirectory 'tmp\ablation-check' | Out-String

foreach ($expected in 'single', 'team', 'compare_benchmarks.py') {
    if ($output -notmatch [regex]::Escape($expected)) {
        throw "WhatIf mode did not describe $expected."
    }
}

Write-Output 'PASS: Agent ablation WhatIf mode is valid.'
