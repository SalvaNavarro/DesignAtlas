[CmdletBinding()]
param(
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

function Write-Step {
    param([string]$Message)
    Write-Host "==> $Message"
}

function Test-HttpReady {
    param(
        [string]$Url,
        [int]$TimeoutSeconds = 30
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 500) {
                return $true
            }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }

    return $false
}

$scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $PSCommandPath }
$repoRoot = Resolve-Path (Join-Path -Path $scriptRoot -ChildPath "..")
$frontendRoot = Join-Path -Path $repoRoot.Path -ChildPath "frontend"
$setupVite = Join-Path -Path $scriptRoot -ChildPath "setup_vite.ps1"

if (-not (Test-Path -LiteralPath $setupVite)) {
    throw "setup_vite.ps1 was not found: $setupVite"
}

Write-Step "Preparing frontend"
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $setupVite -FrontendRoot $frontendRoot
if ($LASTEXITCODE -ne 0) {
    throw "setup_vite.ps1 failed with exit code $LASTEXITCODE."
}

$frontendUrl = "http://127.0.0.1:$FrontendPort/"
$frontendCommand = "cd `"$frontendRoot`"; npm run dev -- --host 127.0.0.1 --port $FrontendPort --strictPort"

Write-Step "Starting Vite frontend: $frontendUrl"
Start-Process powershell.exe -ArgumentList @("-NoExit", "-ExecutionPolicy", "Bypass", "-Command", $frontendCommand)

Write-Step "Waiting for Vite dev server"
if (-not (Test-HttpReady -Url $frontendUrl -TimeoutSeconds 30)) {
    Write-Warning "Vite did not respond at $frontendUrl within 30 seconds. Check the frontend PowerShell window for errors."
} elseif (-not $NoBrowser) {
    Write-Step "Opening browser: $frontendUrl"
    Start-Process $frontendUrl
}

Write-Host ""
Write-Host "Frontend server starting in a separate terminal."
Write-Host "Frontend: $frontendUrl"
