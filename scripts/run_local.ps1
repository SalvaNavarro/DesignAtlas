[CmdletBinding()]
param(
    [int]$BackendPort = 5000,
    [int]$FrontendPort = 5173,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"

trap {
    Write-Host ""
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    if ($_.InvocationInfo -and $_.InvocationInfo.PositionMessage) {
        Write-Host ""
        Write-Host $_.InvocationInfo.PositionMessage
    }
    Write-Host ""
    exit 1
}

function Invoke-StepScript {
    param(
        [string]$FilePath,
        [string[]]$Arguments = @()
    )

    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$FilePath failed with exit code $LASTEXITCODE."
    }
}

$scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $PSCommandPath }
$backendScript = Join-Path -Path $scriptRoot -ChildPath "run_backend_local.ps1"
$frontendScript = Join-Path -Path $scriptRoot -ChildPath "run_frontend_local.ps1"

Invoke-StepScript -FilePath $backendScript -Arguments @("-BackendPort", [string]$BackendPort)

$frontendArgs = @("-FrontendPort", [string]$FrontendPort)
if ($NoBrowser) {
    $frontendArgs += "-NoBrowser"
}
Invoke-StepScript -FilePath $frontendScript -Arguments $frontendArgs

Write-Host ""
Write-Host "Local development servers started."
Write-Host "Backend:  http://127.0.0.1:$BackendPort/"
Write-Host "Frontend: http://127.0.0.1:$FrontendPort/"
