[CmdletBinding()]
param(
    [switch]$RunLocal,
    [string]$ComputerName = $env:DESIGN_ATLAS_SERVER,
    [string]$TargetFolder,
    [string]$AppPath,
    [string]$SiteName,
    [string]$SitesRoot = "C:\inetpub\sites",
    [int]$Port = 0,
    [string]$WsgiHandler = "app.app",
    [string]$Url,
    [string]$ReportPath,
    [pscredential]$Credential
)

$ErrorActionPreference = "Stop"
$ScriptRoot = if ($PSScriptRoot) {
    $PSScriptRoot
} elseif ($PSCommandPath) {
    Split-Path -Parent $PSCommandPath
} else {
    (Get-Location).Path
}
$LatestReportPath = Join-Path -Path $ScriptRoot -ChildPath "debug_log.txt"
$ReportLines = New-Object System.Collections.Generic.List[string]

trap {
    $message = "FATAL: $($_.Exception.Message)"
    Write-Host $message -ForegroundColor Red
    $ReportLines.Add("") | Out-Null
    $ReportLines.Add($message) | Out-Null
    if ($_.InvocationInfo -and $_.InvocationInfo.PositionMessage) {
        $ReportLines.Add($_.InvocationInfo.PositionMessage) | Out-Null
    }

    $fallbackReportPath = if ($ReportPath) { $ReportPath } else { Join-Path -Path $ScriptRoot -ChildPath ("debug_log_{0}.txt" -f (Get-Date -Format "yyyyMMdd_HHmmss")) }
    Set-Content -LiteralPath $fallbackReportPath -Value $ReportLines -Encoding UTF8
    Set-Content -LiteralPath $LatestReportPath -Value $ReportLines -Encoding UTF8
    Write-Host "Report saved to: $fallbackReportPath" -ForegroundColor Cyan
    Write-Host "Latest report saved to: $LatestReportPath" -ForegroundColor Cyan
    exit 1
}

function Write-Report {
    param(
        [string]$Message = "",
        [ConsoleColor]$Color = [ConsoleColor]::Gray
    )

    Write-Host $Message -ForegroundColor $Color
    $ReportLines.Add($Message) | Out-Null
}

function Write-Section {
    param([string]$Title)

    Write-Report ""
    Write-Report "=== $Title ===" Cyan
}

function Write-Pass {
    param([string]$Message)
    Write-Report "[PASS] $Message" Green
}

function Write-WarnLine {
    param([string]$Message)
    Write-Report "[WARN] $Message" Yellow
}

function Write-Fail {
    param([string]$Message)
    Write-Report "[FAIL] $Message" Red
}

function Invoke-External {
    param(
        [Parameter(Mandatory = $true)]
        [string]$FilePath,
        [string[]]$Arguments = @()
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

    [pscustomobject]@{
        ExitCode = $exitCode
        Output = ($output | Out-String).Trim()
    }
}

function Get-ResolvedAppPath {
    if ($AppPath) {
        return [System.IO.Path]::GetFullPath($AppPath)
    }

    if ($TargetFolder) {
        $targetRoot = Join-Path -Path $SitesRoot -ChildPath $TargetFolder
        $current = Join-Path -Path $targetRoot -ChildPath "current"
        if (Test-Path -LiteralPath $current) {
            return [System.IO.Path]::GetFullPath($current)
        }

        return [System.IO.Path]::GetFullPath($targetRoot)
    }

    return [System.IO.Path]::GetFullPath((Join-Path -Path $ScriptRoot -ChildPath "..\.."))
}

function Get-AppRootFromResolvedPath {
    param([string]$ResolvedAppPath)

    if ($TargetFolder) {
        return [System.IO.Path]::GetFullPath((Join-Path -Path $SitesRoot -ChildPath $TargetFolder))
    }

    $leaf = Split-Path -Path $ResolvedAppPath -Leaf
    if ($leaf -eq "current") {
        return [System.IO.Path]::GetFullPath((Split-Path -Path $ResolvedAppPath -Parent))
    }

    return $ResolvedAppPath
}

function Get-JunctionTarget {
    param([string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) {
        return $null
    }

    $item = Get-Item -LiteralPath $Path -Force
    if (-not (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -eq [System.IO.FileAttributes]::ReparsePoint)) {
        return $null
    }

    if ($item.PSObject.Properties.Name -contains "Target" -and $item.Target) {
        if ($item.Target -is [array]) {
            return ($item.Target | Select-Object -First 1)
        }
        return $item.Target
    }

    $dirOutput = & cmd.exe /c "dir /AL `"$([System.IO.Path]::GetDirectoryName($Path))`"" 2>&1
    $escapedName = [regex]::Escape((Split-Path -Path $Path -Leaf))
    foreach ($line in @($dirOutput | Out-String) -split "`r?`n") {
        if ($line -match "<JUNCTION>\s+$escapedName\s+\[(.+)\]") {
            return $matches[1]
        }
    }

    return $null
}

function Test-PythonImport {
    param(
        [string]$PythonExe,
        [string]$ImportName,
        [string]$DisplayName = $ImportName
    )

    $result = Invoke-External -FilePath $PythonExe -Arguments @("-c", "import $ImportName; print('ok')")
    if ($result.ExitCode -eq 0) {
        Write-Pass "Python import works: $DisplayName"
    } else {
        Write-Fail "Python import failed: $DisplayName"
        Write-Report $result.Output
    }
}

function Test-WsgiHandler {
    param(
        [string]$PythonExe,
        [string]$ResolvedAppPath,
        [string]$Handler
    )

    $probePath = Join-Path -Path $ScriptRoot -ChildPath "_debug_wsgi_probe.py"
    $code = @'
import importlib
import os
import sys

app_path = os.environ["DEBUG_FLASK_APP_PATH"]
handler = os.environ["DEBUG_FLASK_WSGI_HANDLER"]

sys.path.insert(0, app_path)
module_name, attr_name = handler.rsplit(".", 1)
module = importlib.import_module(module_name)
app = getattr(module, attr_name)

print(type(app).__name__)
'@

    $previousAppPath = $env:DEBUG_FLASK_APP_PATH
    $previousWsgiHandler = $env:DEBUG_FLASK_WSGI_HANDLER
    $env:DEBUG_FLASK_APP_PATH = $ResolvedAppPath
    $env:DEBUG_FLASK_WSGI_HANDLER = $Handler

    try {
        Set-Content -LiteralPath $probePath -Value $code -Encoding UTF8
        $result = Invoke-External -FilePath $PythonExe -Arguments @($probePath)
        if ($result.ExitCode -eq 0) {
            Write-Pass "WSGI handler imports: $Handler -> $($result.Output)"
        } else {
            Write-Fail "WSGI handler import failed: $Handler"
            Write-Report $result.Output
        }
    } finally {
        if ($null -eq $previousAppPath) {
            Remove-Item Env:\DEBUG_FLASK_APP_PATH -ErrorAction SilentlyContinue
        } else {
            $env:DEBUG_FLASK_APP_PATH = $previousAppPath
        }

        if ($null -eq $previousWsgiHandler) {
            Remove-Item Env:\DEBUG_FLASK_WSGI_HANDLER -ErrorAction SilentlyContinue
        } else {
            $env:DEBUG_FLASK_WSGI_HANDLER = $previousWsgiHandler
        }

        Remove-Item -LiteralPath $probePath -Force -ErrorAction SilentlyContinue
    }
}

function Get-AppCmdPath {
    $path = Join-Path -Path $env:windir -ChildPath "System32\inetsrv\appcmd.exe"
    if (Test-Path -LiteralPath $path) {
        return $path
    }

    return $null
}

function Import-IisModuleIfAvailable {
    if (Get-Module -ListAvailable -Name WebAdministration) {
        Import-Module WebAdministration
        return $true
    }

    return $false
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

if (-not $RunLocal) {
    while ([string]::IsNullOrWhiteSpace($TargetFolder) -and [string]::IsNullOrWhiteSpace($AppPath)) {
        $TargetFolder = Read-Host "Enter target folder name under C:\inetpub\sites"
    }

    if ($TargetFolder) {
        Assert-FolderName -Name $TargetFolder
    }

    Write-Host "Starting server debugger on $ComputerName"

    $scriptPath = if ($PSCommandPath) { $PSCommandPath } else { $MyInvocation.MyCommand.Path }
    if (-not $scriptPath -or -not (Test-Path -LiteralPath $scriptPath)) {
        throw "Could not resolve local debug script path."
    }

    $safeTimestamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $localReportPath = Join-Path -Path $ScriptRoot -ChildPath "debug_log_$safeTimestamp.txt"
    $localLatestReportPath = Join-Path -Path $ScriptRoot -ChildPath "debug_log.txt"
    $remoteReportPath = $ReportPath
    if (-not $remoteReportPath) {
        if ($TargetFolder) {
            $remoteAppRoot = Join-Path -Path $SitesRoot -ChildPath $TargetFolder
        } elseif ($AppPath) {
            $remoteAppRoot = [System.IO.Path]::GetFullPath($AppPath)
            if ((Split-Path -Path $remoteAppRoot -Leaf) -eq "current") {
                $remoteAppRoot = Split-Path -Path $remoteAppRoot -Parent
            }
        } else {
            throw "TargetFolder or AppPath is required for remote debugging."
        }

        $remoteReportDir = Join-Path -Path $remoteAppRoot -ChildPath "debugging"
        $remoteReportPath = Join-Path -Path $remoteReportDir -ChildPath "debug_log_$safeTimestamp.txt"
    }

    $scriptText = Get-Content -LiteralPath $scriptPath -Raw
    $sessionParams = @{ ComputerName = $ComputerName }
    if ($Credential) {
        $sessionParams.Credential = $Credential
    }

    $session = $null
    try {
        if ([string]::IsNullOrWhiteSpace($ComputerName)) { throw "Set DESIGN_ATLAS_SERVER or pass -ComputerName for remote operations." }
        $session = New-PSSession @sessionParams
        $remoteResult = Invoke-Command -Session $session -ScriptBlock {
            param(
                [string]$RemoteScriptText,
                [string]$TargetFolder,
                [string]$AppPath,
                [string]$SiteName,
                [string]$SitesRoot,
                [int]$Port,
                [string]$WsgiHandler,
                [string]$Url,
                [string]$ReportPath
            )

            $remoteScript = [scriptblock]::Create($RemoteScriptText)
            & $remoteScript -RunLocal -TargetFolder $TargetFolder -AppPath $AppPath -SiteName $SiteName -SitesRoot $SitesRoot -Port $Port -WsgiHandler $WsgiHandler -Url $Url -ReportPath $ReportPath

            $latestPath = Join-Path -Path (Split-Path -Path $ReportPath -Parent) -ChildPath "debug_log.txt"
            $reportText = ""
            if (Test-Path -LiteralPath $ReportPath) {
                $reportText = Get-Content -LiteralPath $ReportPath -Raw
            }

            [pscustomobject]@{
                RemoteReportPath = $ReportPath
                RemoteLatestReportPath = $latestPath
                ReportText = $reportText
            }
        } -ArgumentList $scriptText, $TargetFolder, $AppPath, $SiteName, $SitesRoot, $Port, $WsgiHandler, $Url, $remoteReportPath

        $result = @($remoteResult | Where-Object { $_.PSObject.Properties.Name -contains "ReportText" } | Select-Object -Last 1)
        if ($result -and $result.ReportText) {
            Set-Content -LiteralPath $localReportPath -Value $result.ReportText -Encoding UTF8
            Set-Content -LiteralPath $localLatestReportPath -Value $result.ReportText -Encoding UTF8
            Write-Host "Local report saved to: $localReportPath" -ForegroundColor Cyan
            Write-Host "Local latest report saved to: $localLatestReportPath" -ForegroundColor Cyan
            Write-Host "Remote report saved to: $($result.RemoteReportPath)" -ForegroundColor Cyan
        } else {
            Write-WarnLine "Remote debugger finished, but no report text was returned."
            Write-Host "Remote report path: $remoteReportPath" -ForegroundColor Cyan
        }
    } finally {
        if ($session) {
            Remove-PSSession -Session $session
        }
    }

    exit 0
}

$resolvedAppPath = Get-ResolvedAppPath
$appRoot = Get-AppRootFromResolvedPath -ResolvedAppPath $resolvedAppPath
$currentPath = Join-Path -Path $appRoot -ChildPath "current"
$releaseRoot = Join-Path -Path $appRoot -ChildPath "releases"
$sharedRoot = Join-Path -Path $appRoot -ChildPath "shared"
$statePath = Join-Path -Path $appRoot -ChildPath "deployment_state.json"
$expectedWfastCgiPath = Join-Path -Path $resolvedAppPath -ChildPath ".venv\Lib\site-packages\wfastcgi.py"
if (-not $ReportPath) {
    $safeTimestamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $debugLogRoot = Join-Path -Path $appRoot -ChildPath "debugging"
    New-Item -ItemType Directory -Path $debugLogRoot -Force | Out-Null
    $ReportPath = Join-Path -Path $debugLogRoot -ChildPath "debug_log_$safeTimestamp.txt"
    $LatestReportPath = Join-Path -Path $debugLogRoot -ChildPath "debug_log.txt"
} else {
    $debugLogRoot = Split-Path -Path $ReportPath -Parent
    if ($debugLogRoot) {
        New-Item -ItemType Directory -Path $debugLogRoot -Force | Out-Null
        $LatestReportPath = Join-Path -Path $debugLogRoot -ChildPath "debug_log.txt"
    }
}

Write-Report "Flask IIS debug report"
Write-Report "Created: $(Get-Date -Format o)"
Write-Report "AppRoot: $appRoot"
Write-Report "AppPath: $resolvedAppPath"

Write-Section "Deployment State"
Write-Report "Expected current path: $currentPath"
Write-Report "Expected releases path: $releaseRoot"
Write-Report "Expected shared path: $sharedRoot"
Write-Report "Expected state file: $statePath"

$deploymentState = $null
if (Test-Path -LiteralPath $statePath) {
    try {
        $deploymentState = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
        Write-Pass "deployment_state.json exists"
        foreach ($property in @("CurrentRelease", "PreviousRelease", "SiteName", "Port", "WsgiHandler", "CurrentPath", "ReleaseRoot", "SharedRoot")) {
            if ($deploymentState.PSObject.Properties.Name -contains $property) {
                Write-Report "${property}: $($deploymentState.$property)"
            }
        }
        if ($deploymentState.WsgiHandler) {
            $WsgiHandler = $deploymentState.WsgiHandler
        }
    } catch {
        Write-Fail "Could not parse deployment_state.json: $($_.Exception.Message)"
    }
} else {
    Write-WarnLine "deployment_state.json was not found. Rollback state cannot be verified."
}

if (Test-Path -LiteralPath $currentPath) {
    Write-Pass "current path exists"
    $currentItem = Get-Item -LiteralPath $currentPath -Force
    if (($currentItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -eq [System.IO.FileAttributes]::ReparsePoint) {
        Write-Pass "current path is a junction/reparse point"
        $junctionTarget = Get-JunctionTarget -Path $currentPath
        if ($junctionTarget) {
            Write-Report "current target: $junctionTarget"
            if (Test-Path -LiteralPath $junctionTarget) {
                Write-Pass "current target exists"
            } else {
                Write-Fail "current target does not exist: $junctionTarget"
            }

            if ($deploymentState -and $deploymentState.CurrentRelease) {
                $targetLeaf = Split-Path -Path $junctionTarget -Leaf
                if ($targetLeaf -eq $deploymentState.CurrentRelease) {
                    Write-Pass "current target matches deployment_state CurrentRelease"
                } else {
                    Write-Fail "current target '$targetLeaf' does not match deployment_state CurrentRelease '$($deploymentState.CurrentRelease)'"
                }
            }
        } else {
            Write-WarnLine "current is a reparse point, but its target could not be resolved"
        }
    } else {
        Write-Fail "current path exists but is not a junction/reparse point"
    }
} else {
    Write-WarnLine "current path does not exist. This may be expected only for legacy in-place installs."
}

if (Test-Path -LiteralPath $releaseRoot) {
    $releaseDirs = @(Get-ChildItem -LiteralPath $releaseRoot -Directory | Sort-Object Name -Descending)
    Write-Pass "Release folder exists with $($releaseDirs.Count) release(s)"
    foreach ($releaseDir in @($releaseDirs | Select-Object -First 5)) {
        Write-Report "Release: $($releaseDir.Name)"
        foreach ($requiredFile in @("app.py", "web.config", "pyproject.toml", "uv.lock", ".venv\Scripts\python.exe")) {
            $requiredPath = Join-Path -Path $releaseDir.FullName -ChildPath $requiredFile
            if (Test-Path -LiteralPath $requiredPath) {
                Write-Report "  [ok] $requiredFile"
            } else {
                Write-Report "  [missing] $requiredFile"
            }
        }
    }
} else {
    Write-WarnLine "Release folder not found: $releaseRoot"
}

Write-Section "Filesystem"
if (Test-Path -LiteralPath $resolvedAppPath) {
    Write-Pass "App folder exists"
} else {
    Write-Fail "App folder does not exist: $resolvedAppPath"
}

$appPyPath = Join-Path -Path $resolvedAppPath -ChildPath "app.py"
$webConfigPath = Join-Path -Path $resolvedAppPath -ChildPath "web.config"
$venvPython = Join-Path -Path $resolvedAppPath -ChildPath ".venv\Scripts\python.exe"

foreach ($path in @($appPyPath, $webConfigPath, $venvPython)) {
    if (Test-Path -LiteralPath $path) {
        Write-Pass "Found $path"
    } else {
        Write-Fail "Missing $path"
    }
}

$rootWFastCgi = Join-Path -Path $resolvedAppPath -ChildPath "wfastcgi.py"
if (Test-Path -LiteralPath $rootWFastCgi) {
    Write-WarnLine "Root wfastcgi.py still exists. Current scripts prefer the copy inside .venv: $rootWFastCgi"
}

Write-Section "Python"
if (Test-Path -LiteralPath $venvPython) {
    $version = Invoke-External -FilePath $venvPython -Arguments @("--version")
    if ($version.ExitCode -eq 0) {
        Write-Pass "Venv Python runs: $($version.Output)"
    } else {
        Write-Fail "Venv Python failed to run"
        Write-Report $version.Output
    }

    Test-PythonImport -PythonExe $venvPython -ImportName "flask"
    Test-PythonImport -PythonExe $venvPython -ImportName "wfastcgi"

    $wfastcgiPathResult = Invoke-External -FilePath $venvPython -Arguments @("-c", "import pathlib, wfastcgi; print(pathlib.Path(wfastcgi.__file__).resolve())")
    if ($wfastcgiPathResult.ExitCode -eq 0) {
        Write-Pass "wfastcgi path: $($wfastcgiPathResult.Output)"
    } else {
        Write-Fail "Could not resolve wfastcgi path"
        Write-Report $wfastcgiPathResult.Output
    }

    $basePythonResult = Invoke-External -FilePath $venvPython -Arguments @("-c", "import sys; print('executable=' + sys.executable); print('base_executable=' + getattr(sys, '_base_executable', '')); print('prefix=' + sys.prefix); print('base_prefix=' + sys.base_prefix)")
    if ($basePythonResult.ExitCode -eq 0) {
        Write-Report "Python path details:"
        foreach ($line in @($basePythonResult.Output -split "`r?`n")) {
            Write-Report $line
            if ($line -match "^base_executable=(.+)$") {
                $baseExecutable = $matches[1]
                if ($baseExecutable -and (Test-Path -LiteralPath $baseExecutable)) {
                    Write-Pass "Base Python executable exists: $baseExecutable"
                    if ($baseExecutable -like "$env:USERPROFILE*") {
                        Write-WarnLine "Base Python is under the current user's profile. IIS app pool identities often cannot access user-profile Python installs."
                    } elseif ([System.IO.Path]::GetFullPath($baseExecutable).StartsWith($appRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
                        Write-Pass "Base Python is stored under the deployed app root"
                    }
                } elseif ($baseExecutable) {
                    Write-Fail "Base Python executable does not exist or is inaccessible: $baseExecutable"
                }
            }
        }
    } else {
        Write-WarnLine "Could not read Python base path details"
        Write-Report $basePythonResult.Output
    }

    Test-WsgiHandler -PythonExe $venvPython -ResolvedAppPath $resolvedAppPath -Handler $WsgiHandler
}

Write-Section "web.config"
if (Test-Path -LiteralPath $webConfigPath) {
    try {
        [xml]$webConfig = Get-Content -LiteralPath $webConfigPath -Raw
        $handler = $webConfig.SelectSingleNode("/configuration/system.webServer/handlers/add[@name='FlaskHandler']")
        if ($handler) {
            Write-Pass "web.config FlaskHandler exists"
            Write-Report "scriptProcessor: $($handler.scriptProcessor)"
            $expectedScriptProcessor = "$venvPython|$expectedWfastCgiPath"
            if ($handler.scriptProcessor -eq $expectedScriptProcessor) {
                Write-Pass "web.config scriptProcessor points to the current .venv"
            } else {
                Write-Fail "web.config scriptProcessor does not match the current .venv"
                Write-Report "Expected: $expectedScriptProcessor"
            }
        } else {
            Write-Fail "web.config has no FlaskHandler handler mapping"
        }

        foreach ($key in @("WSGI_HANDLER", "PYTHONPATH", "DATABASE_PATH", "ASSET_ROOT", "PREVIEW_ASSETS_ROOT", "DRAFT_ASSETS_ROOT", "UPLOAD_FOLDER", "LOG_ROOT", "FLASK_DEBUG")) {
            $setting = $webConfig.SelectSingleNode("/configuration/appSettings/add[@key='$key']")
            if ($setting) {
                Write-Pass "web.config appSetting $key = $($setting.value)"
                if ($key -eq "PYTHONPATH" -and ([System.IO.Path]::GetFullPath($setting.value).TrimEnd("\") -ne $resolvedAppPath.TrimEnd("\"))) {
                    Write-Fail "web.config PYTHONPATH does not match AppPath"
                }
            } else {
                if ($key -in @("WSGI_HANDLER", "PYTHONPATH")) {
                    Write-WarnLine "web.config appSetting missing: $key"
                } else {
                    Write-WarnLine "web.config shared appSetting missing: $key"
                }
            }
        }
    } catch {
        Write-Fail "Could not parse web.config: $($_.Exception.Message)"
    }
}

Write-Section "IIS"
$iisModuleLoaded = Import-IisModuleIfAvailable
if ($iisModuleLoaded) {
    Write-Pass "WebAdministration module loaded"

    if (-not $SiteName) {
        $matches = @(Get-ChildItem IIS:\Sites | Where-Object {
            [System.IO.Path]::GetFullPath($_.physicalPath).TrimEnd("\") -eq $resolvedAppPath.TrimEnd("\")
        })

        if ($matches.Count -eq 1) {
            $SiteName = $matches[0].Name
            Write-Pass "Matched IIS site by physical path: $SiteName"
        } elseif ($matches.Count -gt 1) {
            Write-WarnLine "Multiple IIS sites point to this app path: $(@($matches | ForEach-Object { $_.Name }) -join ', ')"
        } else {
            Write-WarnLine "No IIS site matched this physical path. Pass -SiteName to inspect a specific site."
        }
    }

    if ($SiteName -and (Test-Path -LiteralPath "IIS:\Sites\$SiteName")) {
        $site = Get-Item -LiteralPath "IIS:\Sites\$SiteName"
        Write-Pass "IIS site exists: $SiteName"
        Write-Report "Physical path: $($site.physicalPath)"
        if ([System.IO.Path]::GetFullPath($site.physicalPath).TrimEnd("\") -eq $resolvedAppPath.TrimEnd("\")) {
            Write-Pass "IIS site physical path matches AppPath"
        } else {
            Write-Fail "IIS site physical path does not match AppPath"
            Write-Report "Expected: $resolvedAppPath"
        }
        Write-Report "State: $($site.state)"
        Write-Report "ID: $($site.id)"

        $appPoolName = $site.applicationPool
        Write-Report "Application pool: $appPoolName"
        if ($appPoolName -and (Test-Path -LiteralPath "IIS:\AppPools\$appPoolName")) {
            $appPool = Get-Item -LiteralPath "IIS:\AppPools\$appPoolName"
            Write-Report "App pool state: $($appPool.state)"
            Write-Report "App pool identityType: $($appPool.processModel.identityType)"
            Write-Report "App pool maxProcesses: $($appPool.processModel.maxProcesses)"
            if ([int]$appPool.processModel.maxProcesses -eq 1) {
                Write-Pass "App pool process limit is 1"
            } else {
                Write-WarnLine "App pool process limit is not 1. SQLite-backed Flask apps are safer with one worker process."
            }
            if ($appPool.processModel.userName) {
                Write-Report "App pool userName: $($appPool.processModel.userName)"
            }
        }

        foreach ($binding in @($site.Bindings.Collection)) {
            Write-Report "Binding: $($binding.protocol) $($binding.bindingInformation)"
            if ($Port -eq 0 -and $binding.protocol -eq "http") {
                $parts = [string]$binding.bindingInformation -split ":"
                $parsedPort = 0
                if ($parts.Count -ge 2 -and [int]::TryParse($parts[1], [ref]$parsedPort)) {
                    $Port = $parsedPort
                }
            }
        }
    } elseif ($SiteName) {
        Write-Fail "IIS site not found: $SiteName"
    }
} else {
    Write-WarnLine "WebAdministration module is not available. IIS site checks skipped."
}

Write-Section "Permissions"
foreach ($path in @($appRoot, $resolvedAppPath, $sharedRoot, $venvPython, $expectedWfastCgiPath)) {
    if (Test-Path -LiteralPath $path) {
        Write-Report "ACL: $path"
        try {
            $aclOutput = & icacls.exe $path 2>&1
            foreach ($line in @($aclOutput | Out-String).Trim() -split "`r?`n") {
                if ($line -match "IIS_IUSRS|IUSR|ApplicationPoolIdentity|Everyone|Users|RX|F") {
                    Write-Report $line
                }
            }
        } catch {
            Write-WarnLine "Could not read ACL for ${path}: $($_.Exception.Message)"
        }
    }
}

$appcmd = Get-AppCmdPath
if ($appcmd -and $SiteName) {
    Write-Section "IIS Handler Mapping"
    $handlerConfig = Invoke-External -FilePath $appcmd -Arguments @("list", "config", $SiteName, "/section:system.webServer/handlers")
    if ($handlerConfig.ExitCode -eq 0) {
        foreach ($line in @($handlerConfig.Output -split "`r?`n" | Where-Object { $_ -match "FlaskHandler|FastCgiModule|scriptProcessor" })) {
            Write-Report $line
        }
    } else {
        Write-WarnLine "Could not read IIS handler config"
        Write-Report $handlerConfig.Output
    }
}

Write-Section "FastCGI Applications"
$appHostConfigPath = Join-Path -Path $env:windir -ChildPath "System32\inetsrv\config\applicationHost.config"
if (Test-Path -LiteralPath $appHostConfigPath) {
    try {
        [xml]$appHostConfig = Get-Content -LiteralPath $appHostConfigPath -Raw
        $fastCgiApps = @($appHostConfig.SelectNodes("/configuration/system.webServer/fastCgi/application"))
        $matchingFastCgi = @($fastCgiApps | Where-Object { $_.fullPath -eq $venvPython })

        if ($matchingFastCgi.Count -eq 1) {
            Write-Pass "One FastCGI application matches the venv Python"
        } elseif ($matchingFastCgi.Count -eq 0) {
            Write-Fail "No FastCGI application matches the venv Python"
        } else {
            Write-WarnLine "$($matchingFastCgi.Count) FastCGI applications match the same venv Python"
        }

        foreach ($entry in $matchingFastCgi) {
            Write-Report "fullPath: $($entry.fullPath)"
            Write-Report "arguments: $($entry.arguments)"
            Write-Report "maxInstances: $($entry.maxInstances)"
            Write-Report "instanceMaxRequests: $($entry.instanceMaxRequests)"
            Write-Report "activityTimeout: $($entry.activityTimeout)"
            Write-Report "requestTimeout: $($entry.requestTimeout)"
            if ($entry.arguments -eq $expectedWfastCgiPath) {
                Write-Pass "FastCGI arguments point to the current .venv wfastcgi.py"
            } else {
                Write-Fail "FastCGI arguments do not point to the current .venv wfastcgi.py"
                Write-Report "Expected: $expectedWfastCgiPath"
            }
            if ([string]$entry.maxInstances -eq "1") {
                Write-Pass "FastCGI maxInstances is 1"
            } else {
                Write-WarnLine "FastCGI maxInstances is not 1. SQLite-backed Flask apps are safer with one FastCGI instance."
            }
            foreach ($envVar in @($entry.environmentVariables.environmentVariable)) {
                Write-Report "env $($envVar.name)=$($envVar.value)"
            }
        }

        $staleFastCgi = @($fastCgiApps | Where-Object {
            ($_.fullPath -like "$appRoot*" -or $_.arguments -like "$appRoot*") -and $_.fullPath -ne $venvPython
        })
        if ($staleFastCgi.Count -gt 0) {
            Write-WarnLine "$($staleFastCgi.Count) stale FastCGI application(s) reference this app root but not the current venv"
            foreach ($entry in $staleFastCgi) {
                Write-Report "stale fullPath: $($entry.fullPath)"
                Write-Report "stale arguments: $($entry.arguments)"
            }
        } else {
            Write-Pass "No stale FastCGI applications found under this app root"
        }
    } catch {
        Write-Fail "Could not parse applicationHost.config: $($_.Exception.Message)"
    }
} else {
    Write-WarnLine "applicationHost.config not found: $appHostConfigPath"
}

Write-Section "HTTP Request"
if (-not $Url -and $Port -gt 0) {
    $Url = "http://localhost:$Port/"
}

if ($Url) {
    Write-Report "Requesting: $Url"
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 15
        Write-Pass "HTTP status: $($response.StatusCode)"
        $bodyPreview = ([string]$response.Content)
        if ($bodyPreview.Length -gt 500) {
            $bodyPreview = $bodyPreview.Substring(0, 500)
        }
        Write-Report "Body preview: $bodyPreview"
    } catch {
        Write-Fail "HTTP request failed: $($_.Exception.Message)"
        if ($_.Exception.Response) {
            Write-Report "HTTP status: $([int]$_.Exception.Response.StatusCode) $($_.Exception.Response.StatusDescription)"
        }
    }
} else {
    Write-WarnLine "No URL tested. Pass -Url or -Port."
}

Write-Section "Recent Logs"
if ($iisModuleLoaded -and $SiteName -and (Test-Path -LiteralPath "IIS:\Sites\$SiteName")) {
    $site = Get-Item -LiteralPath "IIS:\Sites\$SiteName"
    $logDir = Join-Path -Path $env:SystemDrive -ChildPath "inetpub\logs\LogFiles\W3SVC$($site.id)"
    if (Test-Path -LiteralPath $logDir) {
        $latestLog = Get-ChildItem -LiteralPath $logDir -Filter "*.log" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if ($latestLog) {
            Write-Report "Latest IIS log: $($latestLog.FullName)"
            Get-Content -LiteralPath $latestLog.FullName -Tail 20 | ForEach-Object { Write-Report $_ }
        } else {
            Write-WarnLine "No IIS log files found in $logDir"
        }
    } else {
        Write-WarnLine "IIS log folder not found: $logDir"
    }
}

try {
    $events = Get-WinEvent -FilterHashtable @{ LogName = "Application"; StartTime = (Get-Date).AddHours(-2) } -ErrorAction Stop |
        Where-Object { $_.LevelDisplayName -in @("Error", "Warning") } |
        Select-Object -First 15

    if ($events) {
        Write-Report ""
        Write-Report "Recent Application event log errors/warnings:"
        foreach ($event in $events) {
            $message = (($event.Message -split "`r?`n") | Select-Object -First 3) -join " "
            Write-Report "$($event.TimeCreated) [$($event.ProviderName)] $message"
        }
    } else {
        Write-Pass "No recent Application event log errors/warnings in the last 2 hours"
    }
} catch {
    Write-WarnLine "Could not read Windows Application event log: $($_.Exception.Message)"
}

foreach ($logName in @("System", "Microsoft-Windows-IIS-Configuration/Operational", "Microsoft-Windows-IIS-W3SVC-WP/Operational")) {
    try {
        $sitePattern = if ($SiteName) { [regex]::Escape($SiteName) } else { $null }
        $targetPattern = if ($TargetFolder) { [regex]::Escape($TargetFolder) } else { $null }
        $events = Get-WinEvent -FilterHashtable @{ LogName = $logName; StartTime = (Get-Date).AddHours(-2) } -ErrorAction Stop |
            Where-Object {
                $_.LevelDisplayName -in @("Error", "Warning") -and (
                    (-not $sitePattern -and -not $targetPattern) -or
                    ($sitePattern -and $_.Message -match $sitePattern) -or
                    ($targetPattern -and $_.Message -match $targetPattern) -or
                    $_.ProviderName -match "IIS|WAS|W3SVC"
                )
            } |
            Select-Object -First 10

        if ($events) {
            Write-Report ""
            Write-Report "Recent ${logName} event log errors/warnings:"
            foreach ($event in $events) {
                $message = (($event.Message -split "`r?`n") | Select-Object -First 3) -join " "
                Write-Report "$($event.TimeCreated) [$($event.ProviderName)] $message"
            }
        }
    } catch {
        Write-WarnLine "Could not read Windows event log ${logName}: $($_.Exception.Message)"
    }
}

Write-Section "Next Checks"
Write-Report "If WSGI import fails, fix app.py/module imports first."
Write-Report "If Python imports pass but HTTP is 500, inspect the IIS log status/substatus and Application event log lines above."
Write-Report "After rollback, verify current target, IIS physical path, web.config scriptProcessor, and FastCGI arguments all point to the same current release."
Write-Report "If FastCGI has duplicate entries for the same venv Python, rerun remote_install.ps1 with the updated configurator."

Write-Report ""
Write-Report "Report saved to: $ReportPath" Cyan
Write-Report "Latest report saved to: $LatestReportPath" Cyan
Set-Content -LiteralPath $ReportPath -Value $ReportLines -Encoding UTF8
Set-Content -LiteralPath $LatestReportPath -Value $ReportLines -Encoding UTF8
