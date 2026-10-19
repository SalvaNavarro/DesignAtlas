[CmdletBinding()]
param(
    [string]$ComputerName = $env:DESIGN_ATLAS_SERVER,
    [ValidateSet("development", "production")]
    [string]$Environment = "development",
    [string]$TargetFolder,
    [string]$ManifestPath,
    [string]$SitesRoot = "C:\inetpub\sites",
    [pscredential]$Credential,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$AdminArguments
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
    $resolved = Resolve-ManifestEnvironmentValue -Manifest $manifest -PropertyName "targetFolder" -SelectedEnvironment $Environment
    if (-not $resolved) {
        throw "Target folder is required. Add targetFolder to deployment-manifest.json or pass -TargetFolder."
    }

    Assert-FolderName -Name ([string]$resolved)
    return [string]$resolved
}

function Invoke-DevelopmentAdmin {
    $scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $PSCommandPath }
    $repoRoot = Resolve-Path (Join-Path -Path $scriptRoot -ChildPath "..")
    $adminScript = Join-Path -Path $scriptRoot -ChildPath "db_admin.py"
    $pythonExe = Join-Path -Path $repoRoot -ChildPath ".venv\Scripts\python.exe"
    $arguments = @($adminScript, "--environment", "development") + @($AdminArguments)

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
        throw ("Database admin CLI failed with exit code " + $LASTEXITCODE + ".")
    }
}

function Invoke-ProductionAdmin {
    $resolvedTargetFolder = Resolve-TargetFolder
    $invokeParams = @{
        ComputerName = $ComputerName
        ScriptBlock = {
            param(
                [string]$Environment,
                [string]$TargetFolder,
                [string]$SitesRoot,
                [string[]]$AdminArguments
            )

            $appRoot = Join-Path -Path $SitesRoot -ChildPath $TargetFolder
            $currentPath = Join-Path -Path $appRoot -ChildPath "current"
            $pythonExe = Join-Path -Path $currentPath -ChildPath ".venv\Scripts\python.exe"
            $adminScript = Join-Path -Path $currentPath -ChildPath "scripts\db_admin.py"
            $databasePath = Join-Path -Path (Join-Path -Path $appRoot -ChildPath "shared\data") -ChildPath "design-atlas.sqlite3"
            $logRoot = Join-Path -Path (Join-Path -Path $appRoot -ChildPath "shared") -ChildPath "logs"
            $backupScript = Join-Path -Path $currentPath -ChildPath "scripts\backup_shared.ps1"

            foreach ($requiredPath in @($pythonExe, $adminScript, $databasePath, $backupScript)) {
                if (-not (Test-Path -LiteralPath $requiredPath)) {
                    throw ("Required path was not found: " + $requiredPath)
                }
            }

            $arguments = @(
                $adminScript,
                "--environment", $Environment,
                "--database-path", $databasePath,
                "--log-root", $logRoot,
                "--backup-script", $backupScript,
                "--target-folder", $TargetFolder,
                "--sites-root", $SitesRoot
            ) + @($AdminArguments)

            & $pythonExe @arguments
            if ($LASTEXITCODE -ne 0) {
                throw ("Remote database admin CLI failed with exit code " + $LASTEXITCODE + ".")
            }
        }
        ArgumentList = @($Environment, $resolvedTargetFolder, $SitesRoot, $AdminArguments)
    }
    if ($Credential) {
        $invokeParams.Credential = $Credential
    }

    Write-Step ("Running production database admin CLI on " + $ComputerName + " for " + $resolvedTargetFolder)
    if ([string]::IsNullOrWhiteSpace($ComputerName)) { throw "Set DESIGN_ATLAS_SERVER or pass -ComputerName for remote operations." }
    Invoke-Command @invokeParams
}

if ($Environment -eq "production") {
    Invoke-ProductionAdmin
} else {
    Invoke-DevelopmentAdmin
}
