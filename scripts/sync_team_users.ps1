[CmdletBinding()]
param(
    [string]$ComputerName = $env:DESIGN_ATLAS_SERVER,
    [ValidateSet("local", "development", "production")]
    [string]$Environment = "local",
    [string]$TargetFolder,
    [string]$ManifestPath,
    [string]$SitesRoot = "C:\inetpub\sites",
    [pscredential]$Credential,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$SyncArguments
)

$ErrorActionPreference = "Stop"

trap {
    Write-Host
    Write-Host ("ERROR: " + $_.Exception.Message) -ForegroundColor Red
    if ($_.InvocationInfo -and $_.InvocationInfo.PositionMessage) {
        Write-Host
        Write-Host $_.InvocationInfo.PositionMessage
    }
    Write-Host
    exit 1
}

function Write-Step {
    param([string]$Message)
    Write-Host ("==> " + $Message)
}

function Assert-FolderName {
    param([string]$Name)

    if ([string]::IsNullOrWhiteSpace($Name)) {
        throw "Target folder name is required."
    }

    $invalidChars = [System.IO.Path]::GetInvalidFileNameChars()
    if ($Name.IndexOfAny($invalidChars) -ge 0 -or $Name.Contains("\") -or $Name.Contains("/")) {
        throw ("Target folder must be a folder name only, not a path: " + $Name)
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
            throw ("deployment-manifest.json property " + $PropertyName + " is environment-specific. Pass -Environment development or -Environment production.")
        }

        $environmentProperty = $value.PSObject.Properties[$SelectedEnvironment]
        if (-not $environmentProperty) {
            throw ("deployment-manifest.json property " + $PropertyName + " does not define environment " + $SelectedEnvironment + ".")
        }

        return $environmentProperty.Value
    }

    return $value
}

function Resolve-TargetFolder {
    param([string]$SelectedEnvironment)

    if ($TargetFolder) {
        Assert-FolderName -Name $TargetFolder
        return $TargetFolder
    }

    if (-not $ManifestPath) {
        $scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $PSCommandPath }
        $repoRoot = Resolve-Path (Join-Path -Path $scriptRoot -ChildPath "..")
        $script:ManifestPath = Join-Path -Path $repoRoot -ChildPath "deployment-manifest.json"
    }

    $manifest = Get-Content -LiteralPath (Resolve-Path -LiteralPath $ManifestPath) -Raw | ConvertFrom-Json
    $resolved = Resolve-ManifestEnvironmentValue -Manifest $manifest -PropertyName "targetFolder" -SelectedEnvironment $SelectedEnvironment
    if (-not $resolved) {
        throw "Target folder is required. Add targetFolder to deployment-manifest.json or pass -TargetFolder."
    }

    Assert-FolderName -Name ([string]$resolved)
    return [string]$resolved
}

function Resolve-BackupRetentionDays {
    param([string]$SelectedEnvironment)

    if (-not $ManifestPath) {
        $scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $PSCommandPath }
        $repoRoot = Resolve-Path (Join-Path -Path $scriptRoot -ChildPath "..")
        $script:ManifestPath = Join-Path -Path $repoRoot -ChildPath "deployment-manifest.json"
    }

    $manifest = Get-Content -LiteralPath (Resolve-Path -LiteralPath $ManifestPath) -Raw | ConvertFrom-Json
    $resolved = Resolve-ManifestEnvironmentValue -Manifest $manifest -PropertyName "backupRetentionDays" -SelectedEnvironment $SelectedEnvironment
    $retentionDays = 0
    if (-not [int]::TryParse([string]$resolved, [ref]$retentionDays) -or $retentionDays -lt 1) {
        throw "backupRetentionDays must be a positive integer for environment $SelectedEnvironment."
    }

    return $retentionDays
}

function Invoke-LocalSync {
    $scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $PSCommandPath }
    $repoRoot = Resolve-Path (Join-Path -Path $scriptRoot -ChildPath "..")
    $syncScript = Join-Path -Path $scriptRoot -ChildPath "sync_team_users.py"
    $teamJson = Join-Path -Path $repoRoot -ChildPath "backend\team.json"
    $pythonExe = Join-Path -Path $repoRoot -ChildPath ".venv\Scripts\python.exe"
    $arguments = @($syncScript, "--environment", "local", "--team-json", $teamJson) + @($SyncArguments)

    Write-Step "Running local team user sync against local.sqlite3"
    if (Test-Path -LiteralPath $pythonExe) {
        & $pythonExe @arguments
    } else {
        Push-Location -LiteralPath $repoRoot
        try {
            & uv run python @arguments
        } finally {
            Pop-Location
        }
    }

    if ($LASTEXITCODE -ne 0) {
        throw ("Local team user sync failed with exit code " + $LASTEXITCODE + ".")
    }
}

function Invoke-ServerSync {
    param([string]$SelectedEnvironment)

    $resolvedTargetFolder = Resolve-TargetFolder -SelectedEnvironment $SelectedEnvironment
    $backupRetentionDays = if ($SelectedEnvironment -eq "production") { Resolve-BackupRetentionDays -SelectedEnvironment $SelectedEnvironment } else { 0 }
    $sessionParams = @{ ComputerName = $ComputerName }
    if ($Credential) {
        $sessionParams.Credential = $Credential
    }

    $session = $null
    try {
        Write-Step ("Opening PowerShell remoting session: " + $ComputerName)
        if ([string]::IsNullOrWhiteSpace($ComputerName)) { throw "Set DESIGN_ATLAS_SERVER or pass -ComputerName for remote operations." }
        $session = New-PSSession @sessionParams

        Write-Step ("Running " + $SelectedEnvironment + " team user sync on " + $ComputerName + " for " + $resolvedTargetFolder)
        Invoke-Command -Session $session -ScriptBlock {
            param(
                [string]$Environment,
                [string]$TargetFolder,
                [string]$SitesRoot,
                [int]$BackupRetentionDays,
                [string[]]$SyncArguments
            )

            $appRoot = Join-Path -Path $SitesRoot -ChildPath $TargetFolder
            $currentPath = Join-Path -Path $appRoot -ChildPath "current"
            $pythonExe = Join-Path -Path $currentPath -ChildPath ".venv\Scripts\python.exe"
            $syncScript = Join-Path -Path $currentPath -ChildPath "scripts\sync_team_users.py"
            $teamJson = Join-Path -Path $currentPath -ChildPath "backend\team.json"
            $databasePath = Join-Path -Path (Join-Path -Path $appRoot -ChildPath "shared\data") -ChildPath "design-atlas.sqlite3"
            $logRoot = Join-Path -Path (Join-Path -Path $appRoot -ChildPath "shared") -ChildPath "logs"
            $backupScript = Join-Path -Path $currentPath -ChildPath "scripts\backup_shared.ps1"

            foreach ($requiredPath in @($pythonExe, $syncScript, $teamJson, $databasePath)) {
                if (-not (Test-Path -LiteralPath $requiredPath)) {
                    throw ("Required path was not found: " + $requiredPath)
                }
            }

            if ($Environment -eq "production" -and -not (Test-Path -LiteralPath $backupScript)) {
                throw ("Required path was not found: " + $backupScript)
            }

            $arguments = @(
                $syncScript,
                "--environment", $Environment,
                "--database-path", $databasePath,
                "--team-json", $teamJson,
                "--log-root", $logRoot,
                "--target-folder", $TargetFolder,
                "--sites-root", $SitesRoot
            )
            if ($Environment -eq "production") {
                $arguments += @(
                    "--backup-script", $backupScript,
                    "--backup-retention-days", [string]$BackupRetentionDays
                )
            }
            $arguments += @($SyncArguments)

            & $pythonExe @arguments
            if ($LASTEXITCODE -ne 0) {
                throw ("Remote team user sync failed with exit code " + $LASTEXITCODE + ".")
            }
        } -ArgumentList $SelectedEnvironment, $resolvedTargetFolder, $SitesRoot, $backupRetentionDays, $SyncArguments
    } finally {
        if ($session) {
            Remove-PSSession -Session $session
        }
    }
}

if ($Environment -eq "local") {
    Invoke-LocalSync
} else {
    Invoke-ServerSync -SelectedEnvironment $Environment
}
