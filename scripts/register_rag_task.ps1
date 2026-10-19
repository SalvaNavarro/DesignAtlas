[CmdletBinding()]
param(
    [string]$ComputerName = $env:DESIGN_ATLAS_SERVER,
    [string]$SitesRoot = 'C:\inetpub\sites',
    [string]$At = '02:00',
    [pscredential]$Credential
)
$ErrorActionPreference = 'Stop'
$manifest = Get-Content -LiteralPath (Join-Path (Split-Path $PSScriptRoot -Parent) 'deployment-manifest.json') -Raw | ConvertFrom-Json
$folder = [string]$manifest.targetFolder.production
if (-not $folder -or $folder.IndexOfAny([IO.Path]::GetInvalidFileNameChars()) -ge 0 -or $folder -in @('.', '..')) { throw 'Invalid production folder.' }
$parameters = @{
    ComputerName = $ComputerName
    ArgumentList = @($SitesRoot, $folder, $At)
    ScriptBlock = {
        param($Sites, $Folder, $StartTime)
        $ErrorActionPreference = 'Stop'
        $appRoot = Join-Path $Sites $Folder
        $runner = Join-Path $appRoot 'current\scripts\run_rag_worker.ps1'
        foreach ($required in @($runner, (Join-Path $appRoot 'shared\config\rag-worker.json'), (Join-Path $appRoot 'shared\logs\azure_resources\preflight.json'))) {
            if (-not (Test-Path -LiteralPath $required)) { throw ('Required worker file not found: ' + $required) }
        }
        $time = [datetime]::ParseExact($StartTime, 'HH:mm', [Globalization.CultureInfo]::InvariantCulture)
        $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -File "' + $runner + '"')
        # Intentionally nightly to minimize resources. Future workloads may need more
        # frequent indexing; agents MUST obtain the user's explicit approval before
        # increasing this frequency. Do not add --reconcile to routine runs.
        $trigger = New-ScheduledTaskTrigger -Daily -At $time
        $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -RunLevel Highest
        $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
        Register-ScheduledTask -TaskName 'DesignAtlas RAG Index - production' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Nightly production-only indexing of pending task changes. Increased frequency requires user approval.' -Force | Out-Null
        Write-Host ('Registered nightly production indexing at ' + $StartTime + ' (server local time).')
    }
}
if ($Credential) { $parameters.Credential = $Credential }
if ([string]::IsNullOrWhiteSpace($ComputerName)) { throw "Set DESIGN_ATLAS_SERVER or pass -ComputerName for remote operations." }
Invoke-Command @parameters
