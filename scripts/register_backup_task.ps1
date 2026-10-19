[CmdletBinding()]
param(
    [string]$ComputerName = $env:DESIGN_ATLAS_SERVER,
    [ValidateSet('development', 'production')]
    [string]$Environment,
    [string]$TargetFolder,
    [string]$ManifestPath,
    [string]$SitesRoot = 'C:\inetpub\sites',
    [int]$RetentionDays = 0,
    [string]$At = '00:00',
    [pscredential]$Credential,
    [switch]$RunLocal
)

$ErrorActionPreference = 'Stop'

trap {
    Write-Host ''
    Write-Host ('ERROR: ' + $_.Exception.Message) -ForegroundColor Red
    if ($_.InvocationInfo -and $_.InvocationInfo.PositionMessage) {
        Write-Host ''
        Write-Host $_.InvocationInfo.PositionMessage
    }
    Write-Host ''
    exit 1
}

function Write-Step {
    param([string]$Message)
    Write-Host ('==> ' + $Message)
}

function Assert-FolderName {
    param([string]$Name)

    if ([string]::IsNullOrWhiteSpace($Name)) {
        throw 'Target folder name is required.'
    }

    $invalidChars = [System.IO.Path]::GetInvalidFileNameChars()
    if ($Name.IndexOfAny($invalidChars) -ge 0 -or $Name.Contains('\') -or $Name.Contains('/')) {
        throw ('Target folder must be a folder name only, not a path: ' + $Name)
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
            throw ('deployment-manifest.json property ' + $PropertyName + ' is environment-specific. Pass -Environment development or -Environment production.')
        }

        $environmentProperty = $value.PSObject.Properties[$SelectedEnvironment]
        if (-not $environmentProperty) {
            throw ('deployment-manifest.json property ' + $PropertyName + ' does not define environment ' + $SelectedEnvironment + '.')
        }

        return $environmentProperty.Value
    }

    return $value
}

function Resolve-ManifestDefaults {
    if (-not $ManifestPath) {
        $scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $PSCommandPath }
        $candidate = Join-Path -Path $scriptRoot -ChildPath '..\deployment-manifest.json'
        if (Test-Path -LiteralPath $candidate) {
            $script:ManifestPath = $candidate
        }
    }

    if (-not $ManifestPath -or -not (Test-Path -LiteralPath $ManifestPath)) {
        return
    }

    $manifest = Get-Content -LiteralPath (Resolve-Path -LiteralPath $ManifestPath) -Raw | ConvertFrom-Json
    if ([string]::IsNullOrWhiteSpace($script:TargetFolder)) {
        $manifestTargetFolder = Resolve-ManifestEnvironmentValue -Manifest $manifest -PropertyName 'targetFolder' -SelectedEnvironment $Environment
        if ($manifestTargetFolder) {
            $script:TargetFolder = [string]$manifestTargetFolder
        }
    }

    if ($script:RetentionDays -le 0) {
        $manifestRetentionDays = Resolve-ManifestEnvironmentValue -Manifest $manifest -PropertyName 'backupRetentionDays' -SelectedEnvironment $Environment
        if ($manifestRetentionDays) {
            $parsedRetentionDays = 0
            if (-not [int]::TryParse([string]$manifestRetentionDays, [ref]$parsedRetentionDays) -or $parsedRetentionDays -lt 1) {
                throw 'deployment-manifest.json backupRetentionDays must be a positive integer.'
            }
            $script:RetentionDays = $parsedRetentionDays
        }
    }
}

function Register-LocalBackupTask {
    param(
        [string]$ResolvedEnvironment,
        [string]$ResolvedTargetFolder,
        [string]$ResolvedSitesRoot,
        [int]$ResolvedRetentionDays,
        [string]$StartTime
    )

    Assert-FolderName -Name $ResolvedTargetFolder

    $appRoot = Join-Path -Path $ResolvedSitesRoot -ChildPath $ResolvedTargetFolder
    $backupScriptPath = Join-Path -Path $appRoot -ChildPath 'current\scripts\backup_shared.ps1'
    if (-not (Test-Path -LiteralPath $backupScriptPath)) {
        throw ('Backup script was not found: ' + $backupScriptPath)
    }

    $time = [datetime]::ParseExact($StartTime, 'HH:mm', [Globalization.CultureInfo]::InvariantCulture)
    $taskEnvironment = if ($ResolvedEnvironment) { $ResolvedEnvironment } else { $ResolvedTargetFolder }
    $taskName = 'DesignAtlas Shared Backup - ' + $taskEnvironment
    $quote = [char]34
    $actionArguments = @(
        '-NoProfile',
        '-ExecutionPolicy', 'Bypass',
        '-File', ($quote + $backupScriptPath + $quote)
    )
    if ($ResolvedEnvironment) {
        $actionArguments += @('-Environment', $ResolvedEnvironment)
    }
    $actionArguments += @(
        '-TargetFolder', ($quote + $ResolvedTargetFolder + $quote),
        '-SitesRoot', ($quote + $ResolvedSitesRoot + $quote),
        '-RetentionDays', [string]$ResolvedRetentionDays
    )

    Write-Step ('Registering scheduled task: ' + $taskName)
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ($actionArguments -join ' ')
    $trigger = New-ScheduledTaskTrigger -Daily -At $time
    $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Backs up DesignAtlas shared assets and data to shared\backups.' -Force | Out-Null

    Write-Host ('Registered scheduled task: ' + $taskName + ' at ' + $StartTime)
}

Resolve-ManifestDefaults

if ([string]::IsNullOrWhiteSpace($TargetFolder)) {
    throw 'Target folder is required. Add targetFolder to deployment-manifest.json or pass -TargetFolder.'
}
Assert-FolderName -Name $TargetFolder

if ($RetentionDays -lt 1) {
    throw 'RetentionDays is required and must be a positive integer. Add backupRetentionDays to deployment-manifest.json or pass -RetentionDays.'
}

if ($RunLocal) {
    Register-LocalBackupTask -ResolvedEnvironment $Environment -ResolvedTargetFolder $TargetFolder -ResolvedSitesRoot $SitesRoot -ResolvedRetentionDays $RetentionDays -StartTime $At
    return
}

$remoteScriptPath = Join-Path -Path (Join-Path -Path (Join-Path -Path $SitesRoot -ChildPath $TargetFolder) -ChildPath 'current') -ChildPath 'scripts\register_backup_task.ps1'
$invokeParams = @{
    ComputerName = $ComputerName
    ScriptBlock = {
        param(
            [string]$ScriptPath,
            [string]$Environment,
            [string]$TargetFolder,
            [string]$SitesRoot,
            [int]$RetentionDays,
            [string]$At
        )

        if (-not (Test-Path -LiteralPath $ScriptPath)) {
            throw ('Remote register backup script was not found: ' + $ScriptPath)
        }

        $arguments = @(
            '-NoProfile',
            '-ExecutionPolicy', 'Bypass',
            '-File', $ScriptPath,
            '-RunLocal',
            '-TargetFolder', $TargetFolder,
            '-SitesRoot', $SitesRoot,
            '-RetentionDays', [string]$RetentionDays,
            '-At', $At
        )
        if ($Environment) {
            $arguments += @('-Environment', $Environment)
        }

        & powershell.exe @arguments
        if ($LASTEXITCODE -ne 0) {
            throw ('Remote backup task registration failed with exit code ' + $LASTEXITCODE + '.')
        }
    }
    ArgumentList = @($remoteScriptPath, $Environment, $TargetFolder, $SitesRoot, $RetentionDays, $At)
}
if ($Credential) {
    $invokeParams.Credential = $Credential
}

Write-Step ('Registering backup task on ' + $ComputerName + ' for target folder ' + $TargetFolder)
if ([string]::IsNullOrWhiteSpace($ComputerName)) { throw "Set DESIGN_ATLAS_SERVER or pass -ComputerName for remote operations." }
Invoke-Command @invokeParams
