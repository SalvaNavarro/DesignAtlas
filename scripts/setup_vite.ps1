[CmdletBinding()]
param(
    [string]$FrontendRoot,
    [switch]$Force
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

    throw "npm was not found. Install Node.js LTS before setting up the frontend."
}

function Set-JsonFile {
    param(
        [string]$Path,
        [object]$Value
    )

    $json = ($Value | ConvertTo-Json -Depth 20).Replace("\u0026", "&")
    Set-TextFileNoBom -Path $Path -Value $json
}

function Set-TextFileNoBom {
    param(
        [string]$Path,
        [string]$Value
    )

    $encoding = [System.Text.UTF8Encoding]::new($false)
    [System.IO.File]::WriteAllText($Path, $Value, $encoding)
}

$scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $PSCommandPath }
$repoRoot = Resolve-Path (Join-Path -Path $scriptRoot -ChildPath "..")
if (-not $FrontendRoot) {
    $FrontendRoot = Join-Path -Path $repoRoot.Path -ChildPath "frontend"
}

$frontendPath = [System.IO.Path]::GetFullPath($FrontendRoot)
$packageJsonPath = Join-Path -Path $frontendPath -ChildPath "package.json"
$npm = Get-NpmCommand

Write-Step "Using frontend folder: $frontendPath"
New-Item -ItemType Directory -Force -Path $frontendPath | Out-Null

if (-not (Test-Path -LiteralPath $packageJsonPath)) {
    $existingItems = @(Get-ChildItem -LiteralPath $frontendPath -Force)
    if ($existingItems.Count -gt 0 -and -not $Force) {
        throw "frontend exists but is not empty and has no package.json. Rerun with -Force or clean the folder manually."
    }

    if ($existingItems.Count -gt 0 -and $Force) {
        Write-Step "Removing existing frontend contents"
        foreach ($item in $existingItems) {
            Remove-Item -LiteralPath $item.FullName -Recurse -Force
        }
    }

    Write-Step "Creating Vite React TypeScript project"
    Invoke-External -FilePath $npm -Arguments @("create", "vite@latest", ".", "--", "--template", "react-ts") -WorkingDirectory $frontendPath
} else {
    Write-Step "Vite project already exists; keeping existing source files"
}

foreach ($generatedFile in @(".gitignore", "README.md")) {
    $generatedPath = Join-Path -Path $frontendPath -ChildPath $generatedFile
    if (Test-Path -LiteralPath $generatedPath) {
        Write-Step "Removing generated frontend $generatedFile"
        Remove-Item -LiteralPath $generatedPath -Force
    }
}

Write-Step "Installing frontend dependencies"
Invoke-External -FilePath $npm -Arguments @("install") -WorkingDirectory $frontendPath

Write-Step "Installing Tailwind/Vite dependencies"
Invoke-External -FilePath $npm -Arguments @("install", "-D", "tailwindcss", "@tailwindcss/vite") -WorkingDirectory $frontendPath

Write-Step "Ensuring package scripts"
$packageJson = Get-Content -LiteralPath $packageJsonPath -Raw | ConvertFrom-Json
if (-not $packageJson.scripts) {
    $packageJson | Add-Member -MemberType NoteProperty -Name scripts -Value ([pscustomobject]@{})
}
$packageJson.scripts | Add-Member -MemberType NoteProperty -Name dev -Value "vite" -Force
$packageJson.scripts | Add-Member -MemberType NoteProperty -Name build -Value "tsc -b && vite build" -Force
$packageJson.scripts | Add-Member -MemberType NoteProperty -Name preview -Value "vite preview" -Force
Set-JsonFile -Path $packageJsonPath -Value $packageJson

$viteConfigPath = Join-Path -Path $frontendPath -ChildPath "vite.config.ts"
$viteConfig = @'
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});
'@

if (-not (Test-Path -LiteralPath $viteConfigPath)) {
    Write-Step "Writing vite.config.ts"
    Set-TextFileNoBom -Path $viteConfigPath -Value $viteConfig
} else {
    $existingViteConfig = Get-Content -LiteralPath $viteConfigPath -Raw
    if ($existingViteConfig -notmatch "@tailwindcss/vite") {
        Write-Step "Updating vite.config.ts for Tailwind"
        Set-TextFileNoBom -Path $viteConfigPath -Value $viteConfig
    } else {
        Write-Step "vite.config.ts already includes Tailwind"
    }
}

$srcPath = Join-Path -Path $frontendPath -ChildPath "src"
New-Item -ItemType Directory -Force -Path $srcPath | Out-Null

$cssPath = Join-Path -Path $srcPath -ChildPath "index.css"
if (-not (Test-Path -LiteralPath $cssPath)) {
    Write-Step "Writing src/index.css"
    Set-TextFileNoBom -Path $cssPath -Value '@import "tailwindcss";'
} else {
    $css = Get-Content -LiteralPath $cssPath -Raw
    if ($css -notmatch '@import\s+["'']tailwindcss["'']') {
        Write-Step "Adding Tailwind import to src/index.css"
        Set-TextFileNoBom -Path $cssPath -Value ("@import `"tailwindcss`";`r`n`r`n$css")
    }
}

Write-Host ""
Write-Host "Vite frontend is ready."
Write-Host "Development command: cd frontend && npm run dev"
