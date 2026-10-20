[CmdletBinding(SupportsShouldProcess)]
param()

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$docker = Get-Command docker -ErrorAction SilentlyContinue
if ($null -eq $docker) { throw 'Docker client was not found on PATH.' }

$images = @(
    @{ Name = 'forge-sandbox-python:latest'; File = 'backend/sandbox-images/python.Dockerfile' },
    @{ Name = 'forge-sandbox-node:latest'; File = 'backend/sandbox-images/node.Dockerfile' }
)

foreach ($image in $images) {
    $dockerfile = Join-Path $projectRoot $image.File
    if (-not (Test-Path -LiteralPath $dockerfile -PathType Leaf)) { throw "Dockerfile was not found: $dockerfile" }
    if ($PSCmdlet.ShouldProcess($image.Name, "build from $dockerfile")) {
        & $docker.Source build --file $dockerfile --tag $image.Name (Split-Path -Parent $dockerfile)
        if ($LASTEXITCODE -ne 0) { throw "Docker image build failed: $($image.Name)" }
    }
    else {
        Write-Output "[WHATIF] Would build $($image.Name) from $dockerfile"
    }
}

Write-Host 'Sandbox image preparation completed.' -ForegroundColor Green
