$ErrorActionPreference = 'Stop'

$scriptPath = Join-Path $PSScriptRoot 'start-forge.ps1'
$output = & $scriptPath -WhatIf | Out-String

if ($null -ne $LASTEXITCODE -and $LASTEXITCODE -ne 0) {
    throw 'The start script returned a non-zero exit code in WhatIf mode.'
}

foreach ($service in 'Qwen / llama-server', 'Forge API', 'Forge frontend') {
    if ($output -notmatch [regex]::Escape($service)) {
        throw "WhatIf mode did not describe $service."
    }
}

$customModel = 'C:\models\forge-finetuned.gguf'
$customOutput = & $scriptPath -WhatIf -ModelPath $customModel -ContextSize 4096 -Threads 6 | Out-String
if ($customOutput -notmatch [regex]::Escape($customModel) -or $customOutput -notmatch '4096' -or $customOutput -notmatch '-t 6') {
    throw 'WhatIf mode did not propagate the custom model and runtime settings.'
}

$lowMemory = & $scriptPath -WhatIf -LowMemory -ContextSize 4096 -LoraPath 'C:\models\v3.gguf' | Out-String
if ($lowMemory -notmatch '--no-repack --cache-ram 0 --parallel 1' -or
    $lowMemory -notmatch '--lora-init-without-apply' -or $output -match '--no-repack') {
    throw 'The optional low-memory settings must preserve adapter initialization and default behavior.'
}
Write-Output 'PASS: WhatIf mode describes all Forge services.'

$stopScriptPath = Join-Path $PSScriptRoot 'stop-forge.ps1'
if (-not (Test-Path -LiteralPath $stopScriptPath)) {
    throw 'The stop script was not found.'
}
$stopOutput = & $stopScriptPath -WhatIf | Out-String
foreach ($port in 8080, 8000, 5173) {
    if ($stopOutput -notmatch [regex]::Escape("port $port")) {
        throw "WhatIf mode did not describe stopping port $port."
    }
}

Write-Output 'PASS: Stop script describes all Forge service ports.'
