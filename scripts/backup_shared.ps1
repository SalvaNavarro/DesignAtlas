[CmdletBinding()]
param(
    [ValidateSet('development', 'production')]
    [string]$Environment,
    [string]$TargetFolder,
    [string]$SitesRoot = 'C:\inetpub\sites',
    [int]$RetentionDays = 0,
    [string]$ManifestPath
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

function Get-RelativePath {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Root,
        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    $rootPath = [System.IO.Path]::GetFullPath($Root).TrimEnd('\') + '\'
    $fullPath = [System.IO.Path]::GetFullPath($Path)
    if (-not $fullPath.StartsWith($rootPath, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw ('Path is outside backup root: ' + $Path)
    }

    return $fullPath.Substring($rootPath.Length)
}

function Copy-FolderContents {
    param(
        [string]$SourceRoot,
        [string]$DestinationRoot
    )

    New-Item -ItemType Directory -Force -Path $DestinationRoot | Out-Null
    if (-not (Test-Path -LiteralPath $SourceRoot)) {
        return
    }

    foreach ($sourceFile in @(Get-ChildItem -LiteralPath $SourceRoot -Recurse -Force -File)) {
        $relativePath = Get-RelativePath -Root $SourceRoot -Path $sourceFile.FullName
        $destination = Join-Path -Path $DestinationRoot -ChildPath $relativePath
        New-Item -ItemType Directory -Force -Path (Split-Path -Path $destination -Parent) | Out-Null
        Copy-Item -LiteralPath $sourceFile.FullName -Destination $destination -Force
    }
}

function Copy-DataContents {
    param(
        [string]$SourceRoot,
        [string]$DestinationRoot,
        [string]$PythonExe
    )

    New-Item -ItemType Directory -Force -Path $DestinationRoot | Out-Null
    if (-not (Test-Path -LiteralPath $SourceRoot)) {
        return
    }

    $sqliteBackupScript = Join-Path -Path ([System.IO.Path]::GetTempPath()) -ChildPath ('design-atlas_sqlite_backup_' + [System.Guid]::NewGuid().ToString('N') + '.py')
    $sqliteBackupLines = @(
        'import pathlib',
        'import sqlite3',
        'import sys',
        '',
        'source_path = pathlib.Path(sys.argv[1]).resolve()',
        'destination_path = pathlib.Path(sys.argv[2]).resolve()',
        'destination_path.parent.mkdir(parents=True, exist_ok=True)',
        'source = sqlite3.connect(source_path.as_uri() + ''?mode=ro'', uri=True)',
        'destination = sqlite3.connect(destination_path)',
        'try:',
        '    with destination:',
        '        source.backup(destination)',
        'finally:',
        '    destination.close()',
        '    source.close()'
    )
    Set-Content -LiteralPath $sqliteBackupScript -Value $sqliteBackupLines -Encoding UTF8

    try {
        foreach ($sourceFile in @(Get-ChildItem -LiteralPath $SourceRoot -Recurse -Force -File)) {
            $relativePath = Get-RelativePath -Root $SourceRoot -Path $sourceFile.FullName
            $destination = Join-Path -Path $DestinationRoot -ChildPath $relativePath
            New-Item -ItemType Directory -Force -Path (Split-Path -Path $destination -Parent) | Out-Null

            if ($sourceFile.Extension -ieq '.sqlite3') {
                if (-not (Test-Path -LiteralPath $PythonExe)) {
                    throw ('Python executable for SQLite backup was not found: ' + $PythonExe)
                }

                Write-Step ('Creating consistent SQLite backup: data\' + $relativePath)
                & $PythonExe $sqliteBackupScript $sourceFile.FullName $destination
                if ($LASTEXITCODE -ne 0) {
                    throw ('SQLite backup failed for ' + $sourceFile.FullName + '.')
                }
            } else {
                Copy-Item -LiteralPath $sourceFile.FullName -Destination $destination -Force
            }
        }
    } finally {
        Remove-Item -LiteralPath $sqliteBackupScript -Force -ErrorAction SilentlyContinue
    }
}

Resolve-ManifestDefaults

if ([string]::IsNullOrWhiteSpace($TargetFolder)) {
    throw 'Target folder is required. Add targetFolder to deployment-manifest.json or pass -TargetFolder.'
}
Assert-FolderName -Name $TargetFolder

if ($RetentionDays -lt 1) {
    throw 'RetentionDays is required and must be a positive integer. Add backupRetentionDays to deployment-manifest.json or pass -RetentionDays.'
}

$appRoot = Join-Path -Path $SitesRoot -ChildPath $TargetFolder
$currentPath = Join-Path -Path $appRoot -ChildPath 'current'
$sharedRoot = Join-Path -Path $appRoot -ChildPath 'shared'
$assetsRoot = Join-Path -Path $sharedRoot -ChildPath 'assets'
$dataRoot = Join-Path -Path $sharedRoot -ChildPath 'data'
$backupRoot = Join-Path -Path $sharedRoot -ChildPath 'backups'
$pythonExe = Join-Path -Path $currentPath -ChildPath '.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $sharedRoot)) {
    throw ('Shared root was not found: ' + $sharedRoot)
}

New-Item -ItemType Directory -Force -Path $backupRoot | Out-Null

$timestamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$nameToken = if ($Environment) { $Environment } else { $TargetFolder }
$archivePrefix = 'design-atlas-' + $nameToken + '-shared'
$archiveName = $archivePrefix + '-' + $timestamp + '.zip'
$archivePath = Join-Path -Path $backupRoot -ChildPath $archiveName
$stagingRoot = Join-Path -Path ([System.IO.Path]::GetTempPath()) -ChildPath ('design-atlas_shared_backup_' + $timestamp)

try {
    Write-Step ('Preparing shared backup staging: ' + $stagingRoot)
    New-Item -ItemType Directory -Force -Path $stagingRoot | Out-Null
    Copy-FolderContents -SourceRoot $assetsRoot -DestinationRoot (Join-Path -Path $stagingRoot -ChildPath 'assets')
    Copy-DataContents -SourceRoot $dataRoot -DestinationRoot (Join-Path -Path $stagingRoot -ChildPath 'data') -PythonExe $pythonExe

    Write-Step ('Writing backup archive: ' + $archivePath)
    Compress-Archive -Path (Join-Path -Path $stagingRoot -ChildPath '*') -DestinationPath $archivePath -CompressionLevel Optimal -Force

    $cutoff = (Get-Date).AddDays(-$RetentionDays)
    foreach ($oldBackup in @(Get-ChildItem -LiteralPath $backupRoot -Filter ($archivePrefix + '-*.zip') -File | Where-Object { $_.LastWriteTime -lt $cutoff })) {
        Write-Step ('Removing expired backup: ' + $oldBackup.FullName)
        Remove-Item -LiteralPath $oldBackup.FullName -Force
    }

    Write-Host ('Backup complete: ' + $archivePath)
} finally {
    Remove-Item -LiteralPath $stagingRoot -Recurse -Force -ErrorAction SilentlyContinue
}