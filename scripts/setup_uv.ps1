[CmdletBinding()]
param(
    [string]$ProjectRoot,
    [string]$PythonVersion = "3.13",
    [switch]$RemoveExistingVenv,
    [switch]$NoSync,
    [switch]$IncludeDevDependencies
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
        [switch]$AllowFailure
    )

    $previousErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"

    try {
        $output = & $FilePath @Arguments 2>&1
        $exitCode = $LASTEXITCODE
    } catch {
        $output = $_.Exception.Message
        $exitCode = if ($null -ne $LASTEXITCODE) { $LASTEXITCODE } else { 1 }
    } finally {
        $ErrorActionPreference = $previousErrorActionPreference
    }

    if ($exitCode -ne 0 -and -not $AllowFailure) {
        $joined = ($output | Out-String).Trim()
        throw "Command failed: $FilePath $($Arguments -join ' ')`n$joined"
    }

    [pscustomobject]@{
        ExitCode = $exitCode
        Output = ($output | Out-String).Trim()
    }
}

function Resolve-Uv {
    $uv = Get-Command uv -ErrorAction SilentlyContinue
    if ($uv) {
        return $uv.Source
    }

    $candidatePaths = @(
        (Join-Path -Path $env:USERPROFILE -ChildPath ".local\bin\uv.exe"),
        (Join-Path -Path $env:USERPROFILE -ChildPath ".cargo\bin\uv.exe")
    )

    foreach ($candidate in $candidatePaths) {
        if (Test-Path -LiteralPath $candidate) {
            return $candidate
        }
    }

    return $null
}

function Install-Uv {
    Write-Step "Installing uv"
    Invoke-Expression ((Invoke-RestMethod -Uri "https://astral.sh/uv/install.ps1") | Out-String)

    $userLocalBin = Join-Path -Path $env:USERPROFILE -ChildPath ".local\bin"
    $cargoBin = Join-Path -Path $env:USERPROFILE -ChildPath ".cargo\bin"
    $pathParts = @($userLocalBin, $cargoBin) + ($env:PATH -split ";")
    $env:PATH = ($pathParts | Where-Object { $_ } | Select-Object -Unique) -join ";"
}

function Confirm-RemoveVenv {
    param(
        [Parameter(Mandatory = $true)]
        [string]$VenvPath,
        [int]$TimeoutSeconds = 10
    )

    Write-Host ""
    Write-Host ".venv already exists at: $VenvPath"
    Write-Host "Remove existing .venv? [y/N] Default: N in $TimeoutSeconds seconds"

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            if ($Host.UI.RawUI.KeyAvailable) {
                $key = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")
                Write-Host $key.Character
                return ($key.Character -eq "y" -or $key.Character -eq "Y")
            }
        } catch {
            Write-Host "N"
            return $false
        }

        Start-Sleep -Milliseconds 100
    }

    Write-Host "N"
    return $false
}

$repoRoot = if ($ProjectRoot) {
    Resolve-Path -LiteralPath $ProjectRoot
} else {
    Resolve-Path (Join-Path -Path $PSScriptRoot -ChildPath "..")
}
Set-Location -LiteralPath $repoRoot

$uvCacheDir = Join-Path -Path $repoRoot -ChildPath ".uv-cache"
$uvTempDir = Join-Path -Path $repoRoot -ChildPath ".uv-tmp"
$uvPythonInstallDir = Join-Path -Path $repoRoot -ChildPath ".uv-python"
New-Item -ItemType Directory -Force -Path $uvCacheDir, $uvTempDir, $uvPythonInstallDir | Out-Null
$env:UV_CACHE_DIR = $uvCacheDir
$env:UV_PYTHON_INSTALL_DIR = $uvPythonInstallDir
$env:TEMP = $uvTempDir
$env:TMP = $uvTempDir

$uvPath = Resolve-Uv
if (-not $uvPath) {
    Install-Uv
    $uvPath = Resolve-Uv
}

if (-not $uvPath) {
    throw "uv was installed, but uv.exe was not found on PATH or in the standard install locations."
}

Write-Step "Using uv: $uvPath"
Write-Step (Invoke-External -FilePath $uvPath -Arguments @("--version")).Output

if (-not (Test-Path -LiteralPath "pyproject.toml")) {
    Write-Step "Initializing uv project"
    Invoke-External -FilePath $uvPath -Arguments @("init", "--bare") | Out-Null
} else {
    Write-Step "pyproject.toml already exists; skipping uv init"
}

Write-Step "Installing Python $PythonVersion if needed"
Invoke-External -FilePath $uvPath -Arguments @("python", "install", $PythonVersion) | Out-Null

Write-Step "Pinning project Python to $PythonVersion"
Invoke-External -FilePath $uvPath -Arguments @("python", "pin", $PythonVersion) | Out-Null

$venvPath = Join-Path -Path $repoRoot -ChildPath ".venv"
if (Test-Path -LiteralPath $venvPath) {
    if ($RemoveExistingVenv -or (Confirm-RemoveVenv -VenvPath $venvPath)) {
        $resolvedVenvPath = Resolve-Path -LiteralPath $venvPath
        $resolvedRepoRoot = $repoRoot.Path.TrimEnd("\") + "\"
        if (-not $resolvedVenvPath.Path.StartsWith($resolvedRepoRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
            throw "Refusing to remove .venv outside repo root: $resolvedVenvPath"
        }

        Write-Step "Removing existing .venv"
        Remove-Item -LiteralPath $resolvedVenvPath.Path -Recurse -Force
    } else {
        Write-Step "Keeping existing .venv"
    }
}

Write-Step "Creating or updating .venv with Python $PythonVersion"
$venvResult = Invoke-External -FilePath $uvPath -Arguments @("venv", "--python", $PythonVersion, "--seed") -AllowFailure

if ($venvResult.ExitCode -ne 0) {
    Write-Step "uv failed to create venv (exit $($venvResult.ExitCode)); attempting fallback"

    if (Test-Path -LiteralPath $uvTempDir) {
        Write-Step "Removing temporary uv directory: $uvTempDir"
        Remove-Item -LiteralPath $uvTempDir -Recurse -Force -ErrorAction SilentlyContinue
    }

    $pythonLauncher = (Get-Command py -ErrorAction SilentlyContinue) 
    if ($pythonLauncher) {
        Write-Step "Using py launcher to create venv: py -$PythonVersion -m venv .venv"
        Invoke-External -FilePath "py" -Arguments @("-$PythonVersion", "-m", "venv", ".venv") | Out-Null
    } else {
        $pythonCmd = (Get-Command python -ErrorAction SilentlyContinue)
        if (-not $pythonCmd) {
            throw "uv venv failed and no 'py' or 'python' launcher found for fallback. See troubleshooting steps."
        }

        Write-Step "Using python to create venv: python -m venv .venv"
        Invoke-External -FilePath $pythonCmd.Source -Arguments @("-m", "venv", ".venv") | Out-Null
    }
}

if (-not $NoSync) {
    Write-Step "Syncing project environment from uv.lock"
    $syncArgs = @("sync", "--frozen")
    if (-not $IncludeDevDependencies) {
        $syncArgs += "--no-dev"
    }

    Invoke-External -FilePath $uvPath -Arguments $syncArgs | Out-Null
}

$venvPython = Join-Path -Path $repoRoot -ChildPath ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $venvPython)) {
    throw "Expected virtualenv Python was not created: $venvPython"
}

Write-Step "Using venv Python: $venvPython"
Write-Step (Invoke-External -FilePath $venvPython -Arguments @("--version")).Output
Write-Step "UV setup complete"
