[CmdletBinding()]
param(
    [string]$FrontendRoot,
    [switch]$SkipSetup,
    [switch]$SkipInstall,
    [switch]$CleanInstall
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

function Invoke-External {
    param(
        [Parameter(Mandatory = $true)]
        [string]$FilePath,
        [string[]]$Arguments = @(),
        [string]$WorkingDirectory
    )

    $previousLocation = Get-Location
    if ($WorkingDirectory) {
        Set-Location -LiteralPath $WorkingDirectory
    }

    try {
        & $FilePath @Arguments
        if ($LASTEXITCODE -ne 0) {
            throw "Command failed with exit code $LASTEXITCODE`: $FilePath $($Arguments -join ' ')"
        }
    } finally {
        Set-Location -LiteralPath $previousLocation
    }
}

function Get-NpmCommand {
    $npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if ($npm) {
        return $npm.Source
    }

    $npm = Get-Command npm -ErrorAction SilentlyContinue
    if ($npm) {
        return $npm.Source
    }

    throw "npm was not found. Install Node.js LTS before building the frontend."
}

$scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $PSCommandPath }
$repoRoot = Resolve-Path (Join-Path -Path $scriptRoot -ChildPath "..")
if (-not $FrontendRoot) {
    $FrontendRoot = Join-Path -Path $repoRoot.Path -ChildPath "frontend"
}

$frontendPath = [System.IO.Path]::GetFullPath($FrontendRoot)
$setupScript = Join-Path -Path $scriptRoot -ChildPath "setup_vite.ps1"
$packageJsonPath = Join-Path -Path $frontendPath -ChildPath "package.json"
$packageLockPath = Join-Path -Path $frontendPath -ChildPath "package-lock.json"
$nodeModulesPath = Join-Path -Path $frontendPath -ChildPath "node_modules"
$typescriptBinPath = Join-Path -Path $nodeModulesPath -ChildPath ".bin\tsc.cmd"
$distIndexPath = Join-Path -Path $frontendPath -ChildPath "dist\index.html"
$npm = Get-NpmCommand

if (-not $SkipSetup) {
    Write-Step "Preparing Vite frontend"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $setupScript -FrontendRoot $frontendPath
    if ($LASTEXITCODE -ne 0) {
        throw "setup_vite.ps1 failed with exit code $LASTEXITCODE."
    }
}

if (-not (Test-Path -LiteralPath $packageJsonPath)) {
    throw "Frontend package.json was not found: $packageJsonPath"
}

if (-not $SkipInstall) {
    if ($CleanInstall -and (Test-Path -LiteralPath $packageLockPath)) {
        Write-Step "Installing frontend dependencies with npm ci"
        Invoke-External -FilePath $npm -Arguments @("ci") -WorkingDirectory $frontendPath
    } elseif (-not (Test-Path -LiteralPath $nodeModulesPath)) {
        if (Test-Path -LiteralPath $packageLockPath) {
            Write-Step "Installing missing frontend dependencies with npm ci"
            Invoke-External -FilePath $npm -Arguments @("ci") -WorkingDirectory $frontendPath
        } else {
            Write-Step "Installing missing frontend dependencies with npm install"
            Invoke-External -FilePath $npm -Arguments @("install") -WorkingDirectory $frontendPath
        }
    } elseif (-not (Test-Path -LiteralPath $typescriptBinPath)) {
        Write-Step "Repairing incomplete frontend dependencies with npm install"
        Invoke-External -FilePath $npm -Arguments @("install") -WorkingDirectory $frontendPath
    } else {
        Write-Step "Using existing frontend dependencies"
    }
} else {
    Write-Step "Skipping frontend dependency installation"
}

Write-Step "Building frontend for production"
Invoke-External -FilePath $npm -Arguments @("run", "build") -WorkingDirectory $frontendPath

if (-not (Test-Path -LiteralPath $distIndexPath)) {
    throw "Frontend build did not create expected file: $distIndexPath"
}

Write-Host ""
Write-Host "Frontend build complete: $distIndexPath"
