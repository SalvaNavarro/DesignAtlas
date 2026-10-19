[CmdletBinding()]
param(
    [int]$BackendPort = 5000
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

$scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $PSCommandPath }
$repoRoot = Resolve-Path (Join-Path -Path $scriptRoot -ChildPath "..")
$pythonExe = Join-Path -Path $repoRoot.Path -ChildPath ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $pythonExe)) {
    throw "Virtual environment Python was not found: $pythonExe. Run make setup-env first."
}

$backendUrl = "http://127.0.0.1:$BackendPort/"
$backendCommand = "cd `"$($repoRoot.Path)`"; & `"$pythonExe`" -m flask --app app run --host 127.0.0.1 --port $BackendPort --debug"

Write-Step "Starting Flask backend: $backendUrl"
Start-Process powershell.exe -ArgumentList @("-NoExit", "-ExecutionPolicy", "Bypass", "-Command", $backendCommand)

Write-Host ""
Write-Host "Backend server starting in a separate terminal."
Write-Host "Backend: $backendUrl"
