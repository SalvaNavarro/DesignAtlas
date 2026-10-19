[CmdletBinding()]
param(
    [string]$ComputerName = $env:DESIGN_ATLAS_SERVER,
    [ValidateSet("development", "production")]
    [string]$Environment,
    [string]$TargetFolder,
    [int]$Port = 0,
    [int]$BackupRetentionDays = 0,
    [string]$SiteName,
    [string]$WsgiHandler = "app.app",
    [string]$ManifestPath,
    [string]$FfmpegArchivePath = $env:FFMPEG_ARCHIVE_PATH,
    [string]$RemoteStagingRoot = "C:\inetpub\sites\_staging",
    [string]$SitesRoot = "C:\inetpub\sites",
    [pscredential]$Credential,
    [switch]$EnableCgiFeature,
    [switch]$InstallMissingPackages,
    [switch]$KeepRemoteStaging,
    [switch]$DeploySeed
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

function Resolve-ManifestEnvironmentValue {
    param(
        [Parameter(Mandatory = $true)]
        [object]$Manifest,
        [Parameter(Mandatory = $true)]
        [string]$PropertyName,
        [string]$SelectedEnvironment
    )

    $property = $Manifest.PSObject.Properties[$PropertyName]
    if (-not $property) {
        return $null
    }

    $value = $property.Value
    if ($value -is [System.Management.Automation.PSCustomObject]) {
        if ([string]::IsNullOrWhiteSpace($SelectedEnvironment)) {
            throw "deployment-manifest.json property $PropertyName is environment-specific. Pass -Environment development or -Environment production."
        }

        $environmentProperty = $value.PSObject.Properties[$SelectedEnvironment]
        if (-not $environmentProperty) {
            throw "deployment-manifest.json property $PropertyName does not define environment $SelectedEnvironment."
        }

        return $environmentProperty.Value
    }

    return $value
}

function Resolve-ManifestItem {
    param(
        [Parameter(Mandatory = $true)]
        [string]$RepoRoot,
        [Parameter(Mandatory = $true)]
        [string]$RelativePath
    )

    $candidate = Join-Path -Path $RepoRoot -ChildPath $RelativePath
    if (Test-Path -LiteralPath $candidate) {
        return (Resolve-Path -LiteralPath $candidate).Path
    }

    throw "Manifest item was not found: $RelativePath"
}

function Get-RepoRelativePath {
    param(
        [Parameter(Mandatory = $true)]
        [string]$RepoRoot,
        [Parameter(Mandatory = $true)]
        [string]$FullPath
    )

    $root = [System.IO.Path]::GetFullPath($RepoRoot).TrimEnd("\") + "\"
    $path = [System.IO.Path]::GetFullPath($FullPath)
    if (-not $path.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Path is outside repo root: $FullPath"
    }

    return $path.Substring($root.Length)
}

function Test-IsExcluded {
    param(
        [string]$RelativePath,
        [string[]]$Exclude
    )

    $normalizedRelativePath = $RelativePath.Replace("/", "\")
    $leaf = Split-Path -Path $normalizedRelativePath -Leaf

    foreach ($excludeItem in @($Exclude)) {
        $normalizedExclude = ([string]$excludeItem).Replace("/", "\")
        if ($normalizedRelativePath -like $normalizedExclude -or $leaf -like $normalizedExclude) {
            return $true
        }

        if ($normalizedExclude.Contains("\")) {
            if ($normalizedRelativePath.Equals($normalizedExclude, [System.StringComparison]::OrdinalIgnoreCase)) {
                return $true
            }
        } elseif ($leaf.Equals($normalizedExclude, [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
    }

    return $false
}

function Copy-ManifestRelease {
    param(
        [string]$RepoRoot,
        [object]$Manifest,
        [string]$ReleaseRoot
    )

    $exclude = @($Manifest.exclude)
    New-Item -ItemType Directory -Force -Path $ReleaseRoot | Out-Null

    foreach ($file in @($Manifest.files)) {
        $source = Resolve-ManifestItem -RepoRoot $RepoRoot -RelativePath $file
        $relativeSource = Get-RepoRelativePath -RepoRoot $RepoRoot -FullPath $source
        if (Test-IsExcluded -RelativePath $relativeSource -Exclude $exclude) {
            Write-Step "Skipping excluded file: $relativeSource"
            continue
        }

        Write-Step "Staging file: $file"
        Copy-Item -LiteralPath $source -Destination (Join-Path -Path $ReleaseRoot -ChildPath $relativeSource) -Force
    }

    foreach ($folder in @($Manifest.folders)) {
        $source = Resolve-ManifestItem -RepoRoot $RepoRoot -RelativePath $folder
        Write-Step "Staging folder: $folder"
        foreach ($sourceFile in @(Get-ChildItem -LiteralPath $source -Recurse -Force -File)) {
            $relativeSource = Get-RepoRelativePath -RepoRoot $RepoRoot -FullPath $sourceFile.FullName
            if (Test-IsExcluded -RelativePath $relativeSource -Exclude $exclude) {
                Write-Step "Skipping excluded file: $relativeSource"
                continue
            }

            $target = Join-Path -Path $ReleaseRoot -ChildPath $relativeSource
            New-Item -ItemType Directory -Force -Path (Split-Path -Path $target -Parent) | Out-Null
            Copy-Item -LiteralPath $sourceFile.FullName -Destination $target -Force
        }
    }
}

function Copy-SeedSharedContent {
    param(
        [string]$SharedRoot,
        [string]$DatabasePath,
        [string]$ReleaseRoot,
        [string]$SeedFolderName
    )

    $seedRoot = Join-Path -Path $ReleaseRoot -ChildPath $SeedFolderName
    $seedDataRoot = Join-Path -Path $seedRoot -ChildPath "data"
    New-Item -ItemType Directory -Force -Path $seedRoot, $seedDataRoot | Out-Null

    foreach ($folderName in @("assets", "preview_assets", "uploads")) {
        $source = Join-Path -Path $SharedRoot -ChildPath $folderName
        $target = Join-Path -Path $seedRoot -ChildPath $folderName

        if (Test-Path -LiteralPath $source) {
            Write-Step "Staging seed shared folder: shared\$folderName"
            Copy-Item -LiteralPath $source -Destination $target -Recurse -Force
        } else {
            Write-Step "Staging empty seed shared folder: shared\$folderName"
            New-Item -ItemType Directory -Force -Path $target | Out-Null
        }
    }

    Write-Step "Staging seed database: local.sqlite3"
    Copy-Item -LiteralPath $DatabasePath -Destination (Join-Path -Path $seedDataRoot -ChildPath "local.sqlite3") -Force
}

function Get-RemoteUsedPorts {
    param(
        [string]$RemoteComputerName,
        [pscredential]$RemoteCredential
    )

    $invokeParams = @{
        ComputerName = $RemoteComputerName
        ScriptBlock = {
            $ports = New-Object System.Collections.Generic.HashSet[int]

            if (Get-Command Get-NetTCPConnection -ErrorAction SilentlyContinue) {
                foreach ($connection in @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue)) {
                    if ($connection.LocalPort) {
                        [void]$ports.Add([int]$connection.LocalPort)
                    }
                }
            }

            if (Get-Module -ListAvailable -Name WebAdministration) {
                Import-Module WebAdministration
                foreach ($binding in @(Get-WebBinding -Protocol "http" -ErrorAction SilentlyContinue)) {
                    $parts = [string]$binding.bindingInformation -split ":"
                    if ($parts.Count -ge 2) {
                        $parsedPort = 0
                        if ([int]::TryParse($parts[1], [ref]$parsedPort)) {
                            [void]$ports.Add($parsedPort)
                        }
                    }
                }
            }

            @($ports | Sort-Object)
        }
    }

    if ($RemoteCredential) {
        $invokeParams.Credential = $RemoteCredential
    }

    @(Invoke-Command @invokeParams)
}

function Write-UsedPorts {
    param([int[]]$UsedPorts)

    Write-Host ""
    Write-Host "Ports currently in use on $ComputerName and unavailable:"
    if (-not $UsedPorts -or $UsedPorts.Count -eq 0) {
        Write-Host "  None detected"
        return
    }

    $line = "  "
    foreach ($usedPort in $UsedPorts) {
        $token = "$usedPort "
        if (($line.Length + $token.Length) -gt 100) {
            Write-Host $line.TrimEnd()
            $line = "  "
        }

        $line += $token
    }

    if ($line.Trim()) {
        Write-Host $line.TrimEnd()
    }
}

function Get-RemoteTargetInfo {
    param(
        [string]$RemoteComputerName,
        [pscredential]$RemoteCredential,
        [string]$RemoteSitesRoot,
        [string]$RemoteTargetFolder,
        [string]$RequestedSiteName
    )

    $invokeParams = @{
        ComputerName = $RemoteComputerName
        ScriptBlock = {
            param(
                [string]$SitesRoot,
                [string]$TargetFolder,
                [string]$RequestedSiteName
            )

            $appRoot = Join-Path -Path $SitesRoot -ChildPath $TargetFolder
            $currentPath = Join-Path -Path $appRoot -ChildPath "current"
            $statePath = Join-Path -Path $appRoot -ChildPath "deployment_state.json"
            $folderExists = Test-Path -LiteralPath $appRoot
            $state = $null
            if (Test-Path -LiteralPath $statePath) {
                $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
            }

            $site = $null
            if (Get-Module -ListAvailable -Name WebAdministration) {
                Import-Module WebAdministration
                if ($RequestedSiteName -and (Test-Path -LiteralPath "IIS:\Sites\$RequestedSiteName")) {
                    $site = Get-Item -LiteralPath "IIS:\Sites\$RequestedSiteName"
                } elseif ($state -and $state.SiteName -and (Test-Path -LiteralPath "IIS:\Sites\$($state.SiteName)")) {
                    $site = Get-Item -LiteralPath "IIS:\Sites\$($state.SiteName)"
                } elseif (Test-Path -LiteralPath "IIS:\Sites\$TargetFolder") {
                    $site = Get-Item -LiteralPath "IIS:\Sites\$TargetFolder"
                } else {
                    $siteMatches = @(Get-ChildItem IIS:\Sites | Where-Object {
                        $physicalPath = [System.IO.Path]::GetFullPath([string]$_.physicalPath).TrimEnd("\")
                        $physicalPath -eq $currentPath.TrimEnd("\") -or $physicalPath -eq $appRoot.TrimEnd("\")
                    })
                    if ($siteMatches.Count -eq 1) {
                        $site = $siteMatches[0]
                    }
                }
            }

            $port = 0
            if ($site) {
                foreach ($binding in @($site.Bindings.Collection)) {
                    if ($binding.protocol -ne "http") {
                        continue
                    }

                    $parts = [string]$binding.bindingInformation -split ":"
                    $parsedPort = 0
                    if ($parts.Count -ge 2 -and [int]::TryParse($parts[1], [ref]$parsedPort)) {
                        $port = $parsedPort
                        break
                    }
                }
            }

            [pscustomobject]@{
                FolderExists = $folderExists
                AppRoot = $appRoot
                CurrentPath = $currentPath
                SiteName = if ($site) { $site.Name } else { $null }
                Port = $port
                StatePort = if ($state -and $state.Port) { [int]$state.Port } else { 0 }
            }
        }
        ArgumentList = @($RemoteSitesRoot, $RemoteTargetFolder, $RequestedSiteName)
    }

    if ($RemoteCredential) {
        $invokeParams.Credential = $RemoteCredential
    }

    if ([string]::IsNullOrWhiteSpace($ComputerName)) { throw "Set DESIGN_ATLAS_SERVER or pass -ComputerName for remote operations." }
    Invoke-Command @invokeParams
}

$scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $PSCommandPath }
$repoRoot = Resolve-Path (Join-Path -Path $scriptRoot -ChildPath "..")
if (-not $ManifestPath) {
    $ManifestPath = Join-Path -Path $repoRoot -ChildPath "deployment-manifest.json"
}

$seedDatabasePath = Join-Path -Path $repoRoot.Path -ChildPath "local.sqlite3"
$seedSharedRoot = Join-Path -Path $repoRoot.Path -ChildPath "shared"
$seedStagingFolderName = "_seed_shared"

if ($DeploySeed) {
    $confirmation = Read-Host "Are you sure you want to overwrite the existing assets and database from the server? This will delete all existing web content. (Y/N)"
    if ($confirmation -ne "Y" -and $confirmation -ne "y") {
        Write-Host "Seeded deployment cancelled."
        exit 0
    }

    if (-not (Test-Path -LiteralPath $seedDatabasePath)) {
        throw "Seed database was not found: $seedDatabasePath"
    }

    if (-not (Test-Path -LiteralPath $seedSharedRoot)) {
        throw "Seed shared folder was not found: $seedSharedRoot"
    }
}

$resolvedManifestPath = Resolve-Path -LiteralPath $ManifestPath
$manifest = Get-Content -LiteralPath $resolvedManifestPath -Raw | ConvertFrom-Json

$manifestFiles = @($manifest.files)
$manifestFolders = @($manifest.folders)
if ($manifestFiles.Count -eq 0 -and $manifestFolders.Count -eq 0) {
    throw "deployment-manifest.json must include at least one item in 'files' or 'folders'."
}

$targetFolderSource = "command line"
$backupRetentionDaysSource = 'command line'
if ($BackupRetentionDays -le 0) {
    $manifestBackupRetentionDays = Resolve-ManifestEnvironmentValue -Manifest $manifest -PropertyName 'backupRetentionDays' -SelectedEnvironment $Environment
}
if ($BackupRetentionDays -le 0 -and $manifestBackupRetentionDays) {
    $parsedBackupRetentionDays = 0
    if (-not [int]::TryParse([string]$manifestBackupRetentionDays, [ref]$parsedBackupRetentionDays) -or $parsedBackupRetentionDays -lt 1) {
        throw 'deployment-manifest.json backupRetentionDays must be a positive integer.'
    }

    $BackupRetentionDays = $parsedBackupRetentionDays
    $backupRetentionDaysSource = if ($Environment) { 'deployment-manifest.json (' + $Environment + ')' } else { 'deployment-manifest.json' }
}

if ($BackupRetentionDays -lt 1) {
    throw 'BackupRetentionDays is required. Add backupRetentionDays to deployment-manifest.json or pass -BackupRetentionDays.'
}

if ([string]::IsNullOrWhiteSpace($TargetFolder)) {
    $manifestTargetFolder = Resolve-ManifestEnvironmentValue -Manifest $manifest -PropertyName "targetFolder" -SelectedEnvironment $Environment
    if ($manifestTargetFolder) {
        $TargetFolder = [string]$manifestTargetFolder
        $targetFolderSource = if ($Environment) { "deployment-manifest.json ($Environment)" } else { "deployment-manifest.json" }
    }
}

$portSource = "command line"
if ($Port -le 0) {
    $manifestPortValue = Resolve-ManifestEnvironmentValue -Manifest $manifest -PropertyName "port" -SelectedEnvironment $Environment
}
if ($Port -le 0 -and $manifestPortValue) {
    $manifestPort = 0
    if (-not [int]::TryParse([string]$manifestPortValue, [ref]$manifestPort) -or $manifestPort -lt 1 -or $manifestPort -gt 65535) {
        throw "deployment-manifest.json port must be a TCP port between 1 and 65535."
    }

    $Port = $manifestPort
    $portSource = if ($Environment) { "deployment-manifest.json ($Environment)" } else { "deployment-manifest.json" }
}

if ([string]::IsNullOrWhiteSpace($TargetFolder)) {
    throw "Target folder is required. Add 'targetFolder' to deployment-manifest.json or pass -TargetFolder."
}
Assert-FolderName -Name $TargetFolder

Write-Host "Deploying to $ComputerName target folder '$TargetFolder' from $targetFolderSource"
Write-Host "Using IIS port $Port from $portSource"
Start-Sleep -Seconds 1

$targetInfo = Get-RemoteTargetInfo -RemoteComputerName $ComputerName -RemoteCredential $Credential -RemoteSitesRoot $SitesRoot -RemoteTargetFolder $TargetFolder -RequestedSiteName $SiteName
if ($targetInfo.FolderExists) {
    Write-Step "Target folder already exists: $($targetInfo.AppRoot)"
    if ($targetInfo.SiteName) {
        $SiteName = $targetInfo.SiteName
    }

    if ($Port -le 0 -and [int]$targetInfo.Port -gt 0) {
        $Port = [int]$targetInfo.Port
        Write-Step "Reusing existing IIS site port: $Port"
    } elseif ($Port -le 0 -and [int]$targetInfo.StatePort -gt 0) {
        $Port = [int]$targetInfo.StatePort
        Write-Step "Reusing port from deployment_state.json: $Port"
    } elseif ($Port -le 0) {
        throw "Target folder exists, but no IIS HTTP binding port could be found for '$TargetFolder'. Pass -Port explicitly or fix the IIS site binding."
    }
} else {
    Write-Step "Target folder does not exist yet: $($targetInfo.AppRoot)"
    $usedPorts = @()
    try {
        Write-Step "Checking used ports on $ComputerName"
        $usedPorts = @(Get-RemoteUsedPorts -RemoteComputerName $ComputerName -RemoteCredential $Credential)
        Write-UsedPorts -UsedPorts $usedPorts
    } catch {
        Write-Warning "Could not retrieve used ports from ${ComputerName}: $($_.Exception.Message)"
    }

    while ($Port -le 0) {
        $portInput = Read-Host "Enter TCP port for this IIS website"
        $parsedPort = 0
        if ([int]::TryParse($portInput, [ref]$parsedPort) -and $parsedPort -ge 1 -and $parsedPort -le 65535) {
            if ($usedPorts -contains $parsedPort) {
                Write-Warning "Port $parsedPort is already in use on $ComputerName. Choose another port."
                continue
            }
            $Port = $parsedPort
        } else {
            Write-Warning "Enter a valid TCP port number between 1 and 65535."
        }
    }
}

Write-Step "Deploying to $ComputerName"

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$localReleaseRoot = Join-Path -Path ([System.IO.Path]::GetTempPath()) -ChildPath "design-atlas_remote_release_$timestamp"
$remoteStagingPath = "$($RemoteStagingRoot.TrimEnd("\"))\$TargetFolder\$timestamp"
$session = $null

try {
    Write-Step "Preparing local release: $localReleaseRoot"
    Copy-ManifestRelease -RepoRoot $repoRoot.Path -Manifest $manifest -ReleaseRoot $localReleaseRoot
    if ($DeploySeed) {
        Copy-SeedSharedContent -SharedRoot $seedSharedRoot -DatabasePath $seedDatabasePath -ReleaseRoot $localReleaseRoot -SeedFolderName $seedStagingFolderName
    }

    Write-Step "Opening PowerShell remoting session: $ComputerName"
    $sessionParams = @{ ComputerName = $ComputerName }
    if ($Credential) {
        $sessionParams.Credential = $Credential
    }
    if ([string]::IsNullOrWhiteSpace($ComputerName)) { throw "Set DESIGN_ATLAS_SERVER or pass -ComputerName for remote operations." }
    $session = New-PSSession @sessionParams

    Write-Step "Creating remote staging folder: $remoteStagingPath"
    Invoke-Command -Session $session -ScriptBlock {
        param([string]$Path)
        New-Item -ItemType Directory -Force -Path $Path | Out-Null
    } -ArgumentList $remoteStagingPath

    Write-Step "Copying release to remote staging"
    Copy-Item -Path (Join-Path -Path $localReleaseRoot -ChildPath "*") -Destination $remoteStagingPath -ToSession $session -Recurse -Force

    Write-Step "Preparing FFmpeg without requiring server internet access"
    & (Join-Path $PSScriptRoot "stage_ffmpeg.ps1") -Session $session `
        -RemoteStagingPath $remoteStagingPath -LocalStagingPath $localReleaseRoot `
        -PackageManifest (Join-Path $localReleaseRoot "scripts\ffmpeg-package.json") -ArchivePath $FfmpegArchivePath

    Write-Step "Running remote deployment"
    Invoke-Command -Session $session -ScriptBlock {
        param(
            [string]$StagingPath,
            [string]$TargetFolder,
            [string]$SitesRoot,
            [string]$SiteName,
            [int]$Port,
            [string]$Environment,
            [int]$BackupRetentionDays,
            [string]$WsgiHandler,
            [bool]$EnableCgiFeature,
            [bool]$InstallMissingPackages,
            [bool]$DeploySeed,
            [string]$SeedStagingFolderName,
            [string]$Timestamp
        )

        $ErrorActionPreference = "Stop"

        function Write-Step {
            param([string]$Message)
            Write-Host "==> $Message"
        }

        function Invoke-Step {
            param(
                [string]$FilePath,
                [string[]]$Arguments
            )

            & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $FilePath @Arguments
            if ($LASTEXITCODE -ne 0) {
                throw "Remote command failed with exit code $LASTEXITCODE`: $FilePath $($Arguments -join ' ')"
            }
        }

        function New-Junction {
            param(
                [string]$Path,
                [string]$Target
            )

            if (Test-Path -LiteralPath $Path) {
                cmd.exe /c "rmdir `"$Path`"" | Out-Null
                if ($LASTEXITCODE -ne 0) {
                    throw "Failed to remove existing junction: $Path"
                }
            }

            cmd.exe /c "mklink /J `"$Path`" `"$Target`"" | Out-Null
            if ($LASTEXITCODE -ne 0) {
                throw "Failed to create junction: $Path -> $Target"
            }
        }

        function Sync-SeedSharedFolder {
            param(
                [string]$Source,
                [string]$Destination
            )

            if (-not (Test-Path -LiteralPath $Source)) {
                throw "Seed shared folder was not found in remote staging: $Source"
            }

            New-Item -ItemType Directory -Force -Path $Destination | Out-Null
            & robocopy.exe $Source $Destination /MIR /R:2 /W:2 /NFL /NDL /NP | Out-Host
            $exitCode = $LASTEXITCODE
            if ($exitCode -ge 8) {
                throw "Seed shared folder copy failed with robocopy exit code $exitCode`: $Source -> $Destination"
            }
        }

        function Ensure-IisAppStarted {
            param([string]$SiteName)

            if (-not (Get-Module -ListAvailable -Name WebAdministration)) {
                Write-Step "WebAdministration module unavailable; skipping IIS start check"
                return
            }

            Import-Module WebAdministration
            $sitePath = "IIS:\Sites\$SiteName"
            $appPoolPath = "IIS:\AppPools\$SiteName"

            if (Test-Path -LiteralPath $appPoolPath) {
                $appPool = Get-Item -LiteralPath $appPoolPath
                if ($appPool.state -eq "Started") {
                    Write-Step "Restarting IIS application pool: $SiteName"
                    Restart-WebItem $appPoolPath
                } else {
                    Write-Step "Starting IIS application pool: $SiteName"
                    Start-WebItem $appPoolPath
                }
            }

            if (Test-Path -LiteralPath $sitePath) {
                $site = Get-Item -LiteralPath $sitePath
                if ($site.state -eq "Started") {
                    Write-Step "Restarting IIS site: $SiteName"
                    Restart-WebItem $sitePath
                } else {
                    Write-Step "Starting IIS site: $SiteName"
                    Start-WebItem $sitePath
                }
            }
        }

        function Ensure-IisAppStopped {
            param([string]$SiteName)

            if (-not (Get-Module -ListAvailable -Name WebAdministration)) {
                Write-Step "WebAdministration module unavailable; skipping IIS stop check"
                return
            }

            Import-Module WebAdministration
            $sitePath = "IIS:\Sites\$SiteName"
            $appPoolPath = "IIS:\AppPools\$SiteName"

            if (Test-Path -LiteralPath $sitePath) {
                $site = Get-Item -LiteralPath $sitePath
                if ($site.state -eq "Started") {
                    Write-Step "Stopping IIS site before shared content overwrite: $SiteName"
                    Stop-WebItem $sitePath
                } else {
                    Write-Step "IIS site already stopped before shared content overwrite: $SiteName"
                }
            }

            if (Test-Path -LiteralPath $appPoolPath) {
                $appPool = Get-Item -LiteralPath $appPoolPath
                if ($appPool.state -eq "Started") {
                    Write-Step "Stopping IIS app pool before shared content overwrite: $SiteName"
                    Stop-WebItem $appPoolPath
                } else {
                    Write-Step "IIS app pool already stopped before shared content overwrite: $SiteName"
                }
            }
        }

        trap {
            if ($DeploySeed) {
                $fallbackSiteName = if ($SiteName) { $SiteName } else { $TargetFolder }
                try {
                    Write-Step "Deploy-seed failed; attempting to restart IIS runtime before exiting"
                    Ensure-IisAppStarted -SiteName $fallbackSiteName
                } catch {
                    Write-Warning "Could not restart IIS runtime after deploy-seed failure: $($_.Exception.Message)"
                }
            }

            break
        }

        $appRoot = Join-Path -Path $SitesRoot -ChildPath $TargetFolder
        $sharedRoot = Join-Path -Path $appRoot -ChildPath "shared"
        $releaseRoot = Join-Path -Path $appRoot -ChildPath "releases"
        $releasePath = Join-Path -Path $releaseRoot -ChildPath $Timestamp
        $currentPath = Join-Path -Path $appRoot -ChildPath "current"
        $statePath = Join-Path -Path $appRoot -ChildPath "deployment_state.json"

        New-Item -ItemType Directory -Force -Path $appRoot, $sharedRoot, $releaseRoot | Out-Null
        New-Item -ItemType Directory -Force -Path `
            (Join-Path -Path $sharedRoot -ChildPath "assets"), `
            (Join-Path -Path $sharedRoot -ChildPath "preview_assets"), `
            (Join-Path -Path $sharedRoot -ChildPath "draft_assets"), `
            (Join-Path -Path $sharedRoot -ChildPath "uploads"), `
            (Join-Path -Path $sharedRoot -ChildPath "data"), `
            (Join-Path -Path $sharedRoot -ChildPath "backups"), `
            (Join-Path -Path $sharedRoot -ChildPath "logs") | Out-Null

        Write-Step "Checking server FFmpeg before changing the active release"
        $ensureFfmpeg = Join-Path -Path $StagingPath -ChildPath "scripts\ensure_ffmpeg.ps1"
        $ffmpeg = & $ensureFfmpeg -ArchivePath (Join-Path $StagingPath "ffmpeg.zip")
        if (-not $ffmpeg.Executable) { throw 'FFmpeg provisioning did not return an executable.' }

        $legacyItems = @(Get-ChildItem -LiteralPath $appRoot -Force | Where-Object {
            $_.Name -notin @("shared", "releases", "current", "deployment_state.json")
        })
        if ($legacyItems.Count -gt 0) {
            $legacyReleasePath = Join-Path -Path $releaseRoot -ChildPath "legacy_$Timestamp"
            New-Item -ItemType Directory -Force -Path $legacyReleasePath | Out-Null
            foreach ($item in $legacyItems) {
                Move-Item -LiteralPath $item.FullName -Destination (Join-Path -Path $legacyReleasePath -ChildPath $item.Name) -Force
            }
        }

        $copyRelease = Join-Path -Path $StagingPath -ChildPath "scripts\copy_release.ps1"
        $setupUv = Join-Path -Path $StagingPath -ChildPath "scripts\setup_uv.ps1"
        $configurator = Join-Path -Path $StagingPath -ChildPath "scripts\flask_app_configurator.ps1"

        Invoke-Step -FilePath $copyRelease -Arguments @(
            "-TargetFolder", $Timestamp,
            "-SourceRoot", $StagingPath,
            "-SitesRoot", $releaseRoot
        )

        Write-Step 'Copying maintenance scripts into release'
        $releaseScriptsPath = Join-Path -Path $releasePath -ChildPath 'scripts'
        New-Item -ItemType Directory -Force -Path $releaseScriptsPath | Out-Null
        # copy_release.ps1 excludes scripts; explicitly retain server runtime tools here.
        # Registration/copy wrappers for RAG run from the workstation and stay there.
        foreach ($maintenanceScript in @(
            'backup_shared.ps1', 'register_backup_task.ps1', 'db_admin.py', 'db_admin.ps1',
            'sync_team_users.py', 'sync_team_users.ps1',
            'ensure_ffmpeg.ps1', 'ffmpeg-package.json',
            'run_rag_worker.ps1', 'rag_sync.py', 'rag_ingest.py'
        )) {
            $maintenanceScriptSource = Join-Path -Path (Join-Path -Path $StagingPath -ChildPath 'scripts') -ChildPath $maintenanceScript
            if (-not (Test-Path -LiteralPath $maintenanceScriptSource)) {
                throw ('Maintenance script was not found in remote staging: ' + $maintenanceScriptSource)
            }

            Copy-Item -LiteralPath $maintenanceScriptSource -Destination (Join-Path -Path $releaseScriptsPath -ChildPath $maintenanceScript) -Force
        }

        Invoke-Step -FilePath $setupUv -Arguments @(
            "-ProjectRoot", $releasePath,
            "-RemoveExistingVenv"
        )

        $databasePath = Join-Path -Path (Join-Path -Path $sharedRoot -ChildPath "data") -ChildPath "design-atlas.sqlite3"
        $assetRoot = Join-Path -Path $sharedRoot -ChildPath "assets"
        $previewAssetsRoot = Join-Path -Path $sharedRoot -ChildPath "preview_assets"
        $draftAssetsRoot = Join-Path -Path $sharedRoot -ChildPath "draft_assets"
        $uploadFolder = Join-Path -Path $sharedRoot -ChildPath "uploads"
        $logRoot = Join-Path -Path $sharedRoot -ChildPath "logs"
        if ($DeploySeed) {
            Write-Step "Overwriting server shared content from seeded deployment"

            $seedRoot = Join-Path -Path $StagingPath -ChildPath $SeedStagingFolderName
            $seedDatabasePath = Join-Path -Path (Join-Path -Path $seedRoot -ChildPath "data") -ChildPath "local.sqlite3"
            if (-not (Test-Path -LiteralPath $seedDatabasePath)) {
                throw "Seed database was not found in remote staging: $seedDatabasePath"
            }

            $seedSiteName = if ($SiteName) { $SiteName } else { $TargetFolder }
            Ensure-IisAppStopped -SiteName $seedSiteName

            Sync-SeedSharedFolder -Source (Join-Path -Path $seedRoot -ChildPath "assets") -Destination $assetRoot
            Sync-SeedSharedFolder -Source (Join-Path -Path $seedRoot -ChildPath "preview_assets") -Destination $previewAssetsRoot
            Sync-SeedSharedFolder -Source (Join-Path -Path $seedRoot -ChildPath "draft_assets") -Destination $draftAssetsRoot
            Sync-SeedSharedFolder -Source (Join-Path -Path $seedRoot -ChildPath "uploads") -Destination $uploadFolder

            if (Test-Path -LiteralPath $databasePath) {
                $backupPath = Join-Path -Path (Join-Path -Path $sharedRoot -ChildPath "backups") -ChildPath "design-atlas_seed_backup_$Timestamp.sqlite3"
                Write-Step "Backing up existing server database: $backupPath"
                Copy-Item -LiteralPath $databasePath -Destination $backupPath -Force
            }

            Write-Step "Copying seed database to shared data: $databasePath"
            Copy-Item -LiteralPath $seedDatabasePath -Destination $databasePath -Force

            New-Item -ItemType Directory -Force -Path `
                (Join-Path -Path $sharedRoot -ChildPath "data"), `
                (Join-Path -Path $sharedRoot -ChildPath "backups"), `
                (Join-Path -Path $sharedRoot -ChildPath "logs") | Out-Null
        }

        $migrationPath = Join-Path -Path $releasePath -ChildPath "migrations"
        if (Test-Path -LiteralPath $migrationPath) {
            $flaskExe = Join-Path -Path $releasePath -ChildPath ".venv\Scripts\flask.exe"
            $pythonExe = Join-Path -Path $releasePath -ChildPath ".venv\Scripts\python.exe"
            if (-not (Test-Path -LiteralPath $flaskExe)) {
                throw "flask.exe was not found: $flaskExe"
            }
            if (-not (Test-Path -LiteralPath $pythonExe)) {
                throw "python.exe was not found: $pythonExe"
            }

            $databaseExists = Test-Path -LiteralPath $databasePath
            if ($databaseExists) {
                $backupPath = Join-Path -Path (Join-Path -Path $sharedRoot -ChildPath "backups") -ChildPath "design-atlas_migration_$Timestamp.sqlite3"
                Write-Step "Backing up database before migrations: $backupPath"
                Copy-Item -LiteralPath $databasePath -Destination $backupPath -Force
            }

            Push-Location -LiteralPath $releasePath
            try {
                $env:DATABASE_PATH = $databasePath
                $env:ASSET_ROOT = $assetRoot
                $env:PREVIEW_ASSETS_ROOT = $previewAssetsRoot
                $env:DRAFT_ASSETS_ROOT = $draftAssetsRoot
                $env:UPLOAD_FOLDER = $uploadFolder
                $env:LOG_ROOT = $logRoot
                $env:APP_ENV = "production"
                $env:FLASK_DEBUG = "0"
                $env:RAG_SEARCH_FALLBACK_MODE = "keyword_on_unavailable"

                $shouldStampBaseline = $false
                if ($databaseExists) {
                    $schemaProbe = @"
import sqlite3
import sys
path = sys.argv[1]
connection = sqlite3.connect(path)
try:
    rows = connection.execute('select name from sqlite_master where type=?', ('table',))
    tables = set(row[0] for row in rows)
finally:
    connection.close()
app_tables = tables.difference(set(['alembic_version', 'sqlite_sequence']))
print('HAS_APP_TABLES=' + ('1' if app_tables else '0'))
print('HAS_ALEMBIC_VERSION=' + ('1' if 'alembic_version' in tables else '0'))
"@
                    $schemaProbeResult = & $pythonExe -c $schemaProbe $databasePath
                    if ($LASTEXITCODE -ne 0) {
                        throw "Database schema probe failed with exit code $LASTEXITCODE."
                    }
                    $hasAppTables = $schemaProbeResult -contains "HAS_APP_TABLES=1"
                    $hasAlembicVersion = $schemaProbeResult -contains "HAS_ALEMBIC_VERSION=1"
                    $shouldStampBaseline = $hasAppTables -and -not $hasAlembicVersion
                }

                if ($shouldStampBaseline) {
                    Write-Step "Stamping existing database at migration baseline"
                    $stampOutput = & cmd.exe /c "`"$flaskExe`" db stamp 0001_initial_schema 2>&1"
                    $stampExitCode = $LASTEXITCODE
                    $stampOutput | ForEach-Object { Write-Host $_ }
                    if ($stampExitCode -ne 0) {
                        throw "Database migration stamp failed with exit code $stampExitCode."
                    }
                }

                Write-Step "Running database migrations"
                $upgradeOutput = & cmd.exe /c "`"$flaskExe`" db upgrade 2>&1"
                $upgradeExitCode = $LASTEXITCODE
                $upgradeOutput | ForEach-Object { Write-Host $_ }
                if ($upgradeExitCode -ne 0) {
                    throw "Database migration failed with exit code $upgradeExitCode."
                }
            } finally {
                Pop-Location
            }
        }

        $previousRelease = $null
        if (Test-Path -LiteralPath $statePath) {
            $previousState = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
            $previousRelease = $previousState.CurrentRelease
        }

        New-Junction -Path $currentPath -Target $releasePath

        $resolvedSiteName = if ($SiteName) { $SiteName } else { $TargetFolder }
        $configArgs = @(
            "-AppPath", $currentPath,
            "-TargetFolder", $TargetFolder,
            "-SiteName", $resolvedSiteName,
            "-Port", [string]$Port,
            "-WsgiHandler", $WsgiHandler,
            "-FfmpegBinary", $ffmpeg.Executable
        )
        if ($Environment) { $configArgs += @("-RagEnvironment", $Environment) }
        if ($EnableCgiFeature) {
            $configArgs += "-EnableCgiFeature"
        }
        if ($InstallMissingPackages) {
            $configArgs += "-InstallMissingPackages"
        }

        Invoke-Step -FilePath $configurator -Arguments $configArgs

        $state = [ordered]@{
            AppRoot = $appRoot
            SharedRoot = $sharedRoot
            ReleaseRoot = $releaseRoot
            CurrentPath = $currentPath
            CurrentRelease = $Timestamp
            PreviousRelease = $previousRelease
            SiteName = $resolvedSiteName
            Port = $Port
            WsgiHandler = $WsgiHandler
            FfmpegBinary = $ffmpeg.Executable
            DeployedAt = (Get-Date).ToString("o")
        }
        $state | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $statePath -Encoding UTF8

        Ensure-IisAppStarted -SiteName $resolvedSiteName
        Write-Step 'Registering shared backup scheduled task'
        $registerBackupTask = Join-Path -Path $currentPath -ChildPath 'scripts\register_backup_task.ps1'
        $backupTaskArgs = @(
            '-RunLocal'
        )
        if ($Environment) {
            $backupTaskArgs += @('-Environment', $Environment)
        }
        $backupTaskArgs += @(
            '-TargetFolder', $TargetFolder,
            '-SitesRoot', $SitesRoot,
            '-RetentionDays', [string]$BackupRetentionDays
        )
        Invoke-Step -FilePath $registerBackupTask -Arguments $backupTaskArgs


        [pscustomobject]$state
    } -ArgumentList $remoteStagingPath, $TargetFolder, $SitesRoot, $SiteName, $Port, $Environment, $BackupRetentionDays, $WsgiHandler, ([bool]$EnableCgiFeature), ([bool]$InstallMissingPackages), ([bool]$DeploySeed), $seedStagingFolderName, $timestamp

    if (-not $KeepRemoteStaging) {
        Write-Step "Removing remote staging folder: $remoteStagingPath"
        Invoke-Command -Session $session -ScriptBlock {
            param([string]$Path)
            Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction SilentlyContinue
        } -ArgumentList $remoteStagingPath
    }

    Write-Step "Remote install complete: $($SitesRoot.TrimEnd("\"))\$TargetFolder\current"
} finally {
    if ($session) {
        Remove-PSSession -Session $session
    }

    if (Test-Path -LiteralPath $localReleaseRoot) {
        Remove-Item -LiteralPath $localReleaseRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
