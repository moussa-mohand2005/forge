[CmdletBinding(SupportsShouldProcess)]
param()

$ErrorActionPreference = 'Stop'

function Stop-ForgePort {
    param(
        [int]$Port,
        [string]$Label
    )

    $connections = @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
    if ($connections.Count -eq 0) {
        Write-Host "[NOT RUNNING] $Label on port $Port" -ForegroundColor DarkGray
        return
    }

    foreach ($connection in $connections | Sort-Object OwningProcess -Unique) {
        $processId = [int]$connection.OwningProcess
        if ($PSCmdlet.ShouldProcess("$Label (PID $processId)", "stop process tree on port $Port")) {
            & taskkill.exe /PID $processId /T /F | Out-Null
            if ($LASTEXITCODE -ne 0 -and (Get-Process -Id $processId -ErrorAction SilentlyContinue)) {
                throw "Could not stop $Label (PID $processId)."
            }
            Write-Host "[STOPPED] $Label (PID $processId) on port $Port" -ForegroundColor Cyan
        }
        else {
            Write-Output "[WHATIF] $Label would stop process $processId on port $Port"
        }
    }
}

Write-Host 'Stopping Forge local services...' -ForegroundColor White
Stop-ForgePort -Port 8080 -Label 'Qwen / llama-server'
Stop-ForgePort -Port 8000 -Label 'Forge API'
Stop-ForgePort -Port 5173 -Label 'Forge frontend'
Write-Host 'Forge services stopped.' -ForegroundColor Green
