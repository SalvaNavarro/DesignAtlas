[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$TargetFolder,
    [string]$SourceRoot,
    [string]$SitesRoot = "C:\inetpub\sites"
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

function Assert-FolderName {
    param([string]$Name)

    if ([string]::IsNullOrWhiteSpace($Name)) {
        throw "Target folder name is required."
    }

    $invalidChars = [System.IO.Path]::GetInvalidFileNameChars()
    if ($Name.IndexOfAny($invalidChars) -ge 0 -or $Name.Contains("\") -or $Name.Contains("/")) {
        throw "Target folder must be a folder name only, not a path: '$Name'"
    }
}

Assert-FolderName -Name $TargetFolder

$scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $PSCommandPath }
if (-not $SourceRoot) {
    $SourceRoot = Join-Path -Path $scriptRoot -ChildPath ".."
}

$resolvedSourceRoot = Resolve-Path -LiteralPath $SourceRoot
$targetPath = Join-Path -Path $SitesRoot -ChildPath $TargetFolder

Write-Step "Creating target folder: $targetPath"
New-Item -ItemType Directory -Force -Path $targetPath | Out-Null

$excludedDirs = @(".git", ".venv", ".uv-cache", ".uv-tmp", ".uv-python", "__pycache__", "node_modules", "scripts", "_seed_shared")
$excludedFiles = @("*.pyc", "*.pyo", "debug_log*.txt")

Write-Step "Copying release files from $resolvedSourceRoot to $targetPath"
$robocopyArgs = @(
    $resolvedSourceRoot.Path,
    $targetPath,
    "/E",
    "/XD"
) + $excludedDirs + @(
    "/XF"
) + $excludedFiles + @(
    "/R:2",
    "/W:2",
    "/NFL",
    "/NDL",
    "/NP"
)

& robocopy.exe @robocopyArgs | Out-Host
$exitCode = $LASTEXITCODE
if ($exitCode -ge 8) {
    throw "robocopy failed with exit code $exitCode."
}

Write-Step "Release copy complete: $targetPath"
exit 0
