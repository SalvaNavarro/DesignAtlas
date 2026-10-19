[CmdletBinding()]
param(
    [string]$ComputerName = $env:DESIGN_ATLAS_SERVER,
    [ValidateSet("development", "production")]
    [string]$Environment = "production",
    [string]$TargetFolder,
    [string]$ManifestPath,
    [string]$SitesRoot = "C:\inetpub\sites",
    [pscredential]$Credential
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

$resolvedTargetFolder = Resolve-TargetFolder
$invokeParams = @{
    ComputerName = $ComputerName
    ScriptBlock = {
        param(
            [string]$Environment,
            [string]$TargetFolder,
            [string]$SitesRoot
        )

        $appRoot = Join-Path -Path $SitesRoot -ChildPath $TargetFolder
        $currentPath = Join-Path -Path $appRoot -ChildPath "current"
        $flaskExe = Join-Path -Path $currentPath -ChildPath ".venv\Scripts\flask.exe"
        $databasePath = Join-Path -Path (Join-Path -Path $appRoot -ChildPath "shared\data") -ChildPath "design-atlas.sqlite3"

        foreach ($requiredPath in @($currentPath, $flaskExe, $databasePath)) {
            if (-not (Test-Path -LiteralPath $requiredPath)) {
                throw ("Required path was not found: " + $requiredPath)
            }
        }

        $env:DATABASE_PATH = $databasePath
        $env:APP_ENV = $Environment
        $env:FLASK_DEBUG = "0"

        Write-Host ("Environment: " + $Environment)
        Write-Host ("Target folder: " + $TargetFolder)
        Write-Host ("Database: " + $databasePath)
        Write-Host

        function Invoke-FlaskDbCommand {
            param([string[]]$Arguments)

            $startInfo = New-Object System.Diagnostics.ProcessStartInfo
            $startInfo.FileName = $flaskExe
            $startInfo.Arguments = $Arguments -join " "
            $startInfo.WorkingDirectory = $currentPath
            $startInfo.UseShellExecute = $false
            $startInfo.RedirectStandardOutput = $true
            $startInfo.RedirectStandardError = $true

            $process = New-Object System.Diagnostics.Process
            $process.StartInfo = $startInfo
            [void]$process.Start()
            $stdout = $process.StandardOutput.ReadToEnd()
            $stderr = $process.StandardError.ReadToEnd()
            $process.WaitForExit()

            if (-not [string]::IsNullOrWhiteSpace($stdout)) {
                Write-Host $stdout.TrimEnd()
            }
            if (-not [string]::IsNullOrWhiteSpace($stderr)) {
                Write-Host $stderr.TrimEnd()
            }
            if ($process.ExitCode -ne 0) {
                throw ("flask " + ($Arguments -join " ") + " failed with exit code " + $process.ExitCode + ".")
            }
        }

        Push-Location -LiteralPath $currentPath
        try {
            Write-Host "Database current revision:"
            Invoke-FlaskDbCommand -Arguments @("db", "current")

            Write-Host
            Write-Host "Deployed code migration head:"
            Invoke-FlaskDbCommand -Arguments @("db", "heads")
        } finally {
            Pop-Location
        }
    }
    ArgumentList = @($Environment, $resolvedTargetFolder, $SitesRoot)
}
if ($Credential) {
    $invokeParams.Credential = $Credential
}

Write-Step ("Checking database migration status on " + $ComputerName + " for " + $resolvedTargetFolder)
if ([string]::IsNullOrWhiteSpace($ComputerName)) { throw "Set DESIGN_ATLAS_SERVER or pass -ComputerName for remote operations." }
Invoke-Command @invokeParams

