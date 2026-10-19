[CmdletBinding()]
param(
    [ValidateSet('local', 'development')][string]$Environment = 'local',
    [string]$ComputerName = $env:DESIGN_ATLAS_SERVER,
    [string]$SitesRoot = 'C:\inetpub\sites',
    [string]$ConfigPath,
    [pscredential]$Credential
)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path $PSScriptRoot -Parent
if (-not $ConfigPath) { $ConfigPath = Join-Path $repoRoot 'devtools\rag-tester.local.json' }
$config = Get-Content -LiteralPath $ConfigPath -Raw | ConvertFrom-Json
if (-not $config.projectId -or $null -eq $config.taskNo -or $config.taskNo -lt 0) {
    throw 'Configure the production projectId and taskNo in devtools/rag-tester.local.json first.'
}
$manifest = Get-Content -LiteralPath (Join-Path $repoRoot 'deployment-manifest.json') -Raw | ConvertFrom-Json
$productionFolder = [string]$manifest.targetFolder.production
$developmentFolder = [string]$manifest.targetFolder.development
foreach ($folder in @($productionFolder, $developmentFolder)) {
    if (-not $folder -or $folder.IndexOfAny([IO.Path]::GetInvalidFileNameChars()) -ge 0 -or $folder -in @('.', '..')) {
        throw 'Invalid deployment target folder.'
    }
}
if ($productionFolder -eq $developmentFolder) { throw 'Production and development must have different folders.' }
$sessionOptions = @{ ComputerName = $ComputerName }
if ($Credential) { $sessionOptions.Credential = $Credential }
$session = $null
$remoteStage = $null
$localBundle = Join-Path ([IO.Path]::GetTempPath()) ('atlas-rag-' + [guid]::NewGuid() + '.zip')
try {
    if ([string]::IsNullOrWhiteSpace($ComputerName)) { throw "Set DESIGN_ATLAS_SERVER or pass -ComputerName for remote operations." }
    $session = New-PSSession @sessionOptions
    $remoteStage = Invoke-Command -Session $session -ScriptBlock {
        $directory = Join-Path ([IO.Path]::GetTempPath()) ('atlas-rag-' + [guid]::NewGuid())
        New-Item -ItemType Directory -Path $directory | Out-Null
        $directory
    }
    Copy-Item -LiteralPath (Join-Path $repoRoot 'devtools\rag_tester.py') -Destination (Join-Path $remoteStage 'rag_tester.py') -ToSession $session
    Invoke-Command -Session $session -ScriptBlock {
        param($Stage, $Sites, $Production, $ProjectId, $TaskNo)
        $appRoot = Join-Path $Sites $Production
        $python = Join-Path $appRoot 'current\.venv\Scripts\python.exe'
        & $python (Join-Path $Stage 'rag_tester.py') export --database (Join-Path $appRoot 'shared\data\design-atlas.sqlite3') --assets (Join-Path $appRoot 'shared\assets') --project-id $ProjectId --task-no $TaskNo --bundle (Join-Path $Stage 'task.zip')
        if ($LASTEXITCODE -ne 0) { throw 'Production export failed; destination unchanged.' }
    } -ArgumentList $remoteStage, $SitesRoot, $productionFolder, ([string]$config.projectId), ([int]$config.taskNo)
    if ($Environment -eq 'development') {
        Invoke-Command -Session $session -ScriptBlock {
            param($Stage, $Sites, $Development)
            $appRoot = Join-Path $Sites $Development
            $python = Join-Path $appRoot 'current\.venv\Scripts\python.exe'
            & $python (Join-Path $Stage 'rag_tester.py') import --environment development --database (Join-Path $appRoot 'shared\data\design-atlas.sqlite3') --assets (Join-Path $appRoot 'shared\assets') --state (Join-Path $appRoot 'shared\logs\rag-tester.json') --bundle (Join-Path $Stage 'task.zip')
            if ($LASTEXITCODE -ne 0) { throw 'Development import failed.' }
        } -ArgumentList $remoteStage, $SitesRoot, $developmentFolder
    } else {
        Copy-Item -FromSession $session -LiteralPath (Join-Path $remoteStage 'task.zip') -Destination $localBundle
        $python = Join-Path $repoRoot '.venv\Scripts\python.exe'
        Push-Location $repoRoot
        try {
            # Read configured local paths without loading Flask or printing credentials.
            $pathsJson = @'
import json
from backend.config import Config
from sqlalchemy.engine import make_url
print(json.dumps(dict(database=make_url(Config.SQLALCHEMY_DATABASE_URI).database, assets=str(Config.ASSET_ROOT), state=str(Config.RAG_TESTER_STATE_PATH))))
'@ | & $python -
            if ($LASTEXITCODE -ne 0) { throw 'Could not resolve local configuration.' }
            $paths = $pathsJson | ConvertFrom-Json
            & $python (Join-Path $repoRoot 'devtools\rag_tester.py') import --environment local --database $paths.database --assets $paths.assets --state $paths.state --bundle $localBundle
            if ($LASTEXITCODE -ne 0) { throw 'Local import failed.' }
        } finally { Pop-Location }
    }
} finally {
    if (Test-Path -LiteralPath $localBundle) { Remove-Item -LiteralPath $localBundle -Force }
    if ($session) {
        if ($remoteStage) {
            Invoke-Command -Session $session -ScriptBlock {
                param($Stage)
                $resolved = [IO.Path]::GetFullPath($Stage)
                $tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\'
                if (-not $resolved.StartsWith($tempRoot, [StringComparison]::OrdinalIgnoreCase) -or (Split-Path $resolved -Leaf) -notlike 'atlas-rag-*') { throw 'Unexpected staging path.' }
                foreach ($name in @('rag_tester.py', 'task.zip', 'task.partial')) {
                    $file = Join-Path $resolved $name
                    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file -Force }
                }
                Remove-Item -LiteralPath $resolved
            } -ArgumentList $remoteStage
        }
        Remove-PSSession $session
    }
}
