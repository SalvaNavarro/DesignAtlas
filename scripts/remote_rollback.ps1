[CmdletBinding()]
param(
    [string]$ComputerName = $env:DESIGN_ATLAS_SERVER,
    [ValidateSet("development", "production")]
    [string]$Environment,
    [string]$TargetFolder,
    [string]$Release,
    [string]$ManifestPath,
    [string]$SitesRoot = "C:\inetpub\sites",
    [pscredential]$Credential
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

$scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $PSCommandPath }
$repoRoot = Resolve-Path (Join-Path -Path $scriptRoot -ChildPath "..")
if (-not $ManifestPath) {
    $ManifestPath = Join-Path -Path $repoRoot -ChildPath "deployment-manifest.json"
}

$resolvedManifestPath = Resolve-Path -LiteralPath $ManifestPath
$manifest = Get-Content -LiteralPath $resolvedManifestPath -Raw | ConvertFrom-Json

$targetFolderSource = "command line"
if ([string]::IsNullOrWhiteSpace($TargetFolder)) {
    $manifestTargetFolder = Resolve-ManifestEnvironmentValue -Manifest $manifest -PropertyName "targetFolder" -SelectedEnvironment $Environment
    if ($manifestTargetFolder) {
        $TargetFolder = [string]$manifestTargetFolder
        $targetFolderSource = if ($Environment) { "deployment-manifest.json ($Environment)" } else { "deployment-manifest.json" }
    }
}

if ([string]::IsNullOrWhiteSpace($TargetFolder)) {
    throw "Target folder is required. Add 'targetFolder' to deployment-manifest.json or pass -TargetFolder."
}
Assert-FolderName -Name $TargetFolder

Write-Host "Rolling back $ComputerName target folder '$TargetFolder' from $targetFolderSource"
Start-Sleep -Seconds 1

Write-Step "Rolling back on $ComputerName"

$sessionParams = @{ ComputerName = $ComputerName }
if ($Credential) {
    $sessionParams.Credential = $Credential
}

$session = $null
try {
    if ([string]::IsNullOrWhiteSpace($ComputerName)) { throw "Set DESIGN_ATLAS_SERVER or pass -ComputerName for remote operations." }
    $session = New-PSSession @sessionParams
    Invoke-Command -Session $session -ScriptBlock {
        param(
            [string]$TargetFolder,
            [string]$Release,
            [string]$SitesRoot
        )

        $ErrorActionPreference = "Stop"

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

        function Set-XmlAttribute {
            param(
                [System.Xml.XmlElement]$Element,
                [string]$Name,
                [string]$Value
            )

            $Element.SetAttribute($Name, $Value)
        }

        function Save-XmlDocument {
            param(
                [xml]$Document,
                [string]$Path
            )

            $settings = [System.Xml.XmlWriterSettings]::new()
            $settings.Encoding = [System.Text.UTF8Encoding]::new($false)
            $settings.Indent = $true

            $writer = [System.Xml.XmlWriter]::Create($Path, $settings)
            try {
                $Document.Save($writer)
            } finally {
                $writer.Close()
            }
        }

        function Set-WebConfigFastCgiPaths {
            param(
                [string]$CurrentPath,
                [string]$PythonExe,
                [string]$WFastCgiPath,
                [string]$WsgiHandler,
                [hashtable]$Environment
            )

            $webConfigPath = Join-Path -Path $CurrentPath -ChildPath "web.config"
            if (-not (Test-Path -LiteralPath $webConfigPath)) {
                throw "web.config was not found after rollback: $webConfigPath"
            }

            [xml]$webConfig = Get-Content -LiteralPath $webConfigPath -Raw
            $configuration = $webConfig.SelectSingleNode("/configuration")
            if (-not $configuration) {
                $configuration = $webConfig.CreateElement("configuration")
                [void]$webConfig.AppendChild($configuration)
            }

            $appSettings = $webConfig.SelectSingleNode("/configuration/appSettings")
            if (-not $appSettings) {
                $appSettings = $webConfig.CreateElement("appSettings")
                [void]$configuration.AppendChild($appSettings)
            }

            $desiredSettings = @{
                WSGI_HANDLER = $WsgiHandler
                PYTHONPATH = $CurrentPath
            }
            foreach ($key in $Environment.Keys) {
                $desiredSettings[$key] = $Environment[$key]
            }

            foreach ($key in $desiredSettings.Keys) {
                $setting = $appSettings.SelectSingleNode("add[@key='$key']")
                if (-not $setting) {
                    $setting = $webConfig.CreateElement("add")
                    Set-XmlAttribute -Element $setting -Name "key" -Value $key
                    [void]$appSettings.AppendChild($setting)
                }
                Set-XmlAttribute -Element $setting -Name "value" -Value $desiredSettings[$key]
            }

            $systemWebServer = $webConfig.SelectSingleNode("/configuration/system.webServer")
            if (-not $systemWebServer) {
                $systemWebServer = $webConfig.CreateElement("system.webServer")
                [void]$configuration.AppendChild($systemWebServer)
            }

            $handlers = $webConfig.SelectSingleNode("/configuration/system.webServer/handlers")
            if (-not $handlers) {
                $handlers = $webConfig.CreateElement("handlers")
                [void]$systemWebServer.AppendChild($handlers)
            }

            foreach ($node in @($handlers.SelectNodes("add[@name='FlaskHandler']"))) {
                [void]$handlers.RemoveChild($node)
            }

            if (-not $handlers.SelectSingleNode("remove[@name='FlaskHandler']")) {
                $remove = $webConfig.CreateElement("remove")
                Set-XmlAttribute -Element $remove -Name "name" -Value "FlaskHandler"
                [void]$handlers.AppendChild($remove)
            }

            $handler = $webConfig.CreateElement("add")
            Set-XmlAttribute -Element $handler -Name "name" -Value "FlaskHandler"
            Set-XmlAttribute -Element $handler -Name "path" -Value "*"
            Set-XmlAttribute -Element $handler -Name "verb" -Value "*"
            Set-XmlAttribute -Element $handler -Name "modules" -Value "FastCgiModule"
            Set-XmlAttribute -Element $handler -Name "scriptProcessor" -Value "$PythonExe|$WFastCgiPath"
            Set-XmlAttribute -Element $handler -Name "resourceType" -Value "Unspecified"
            Set-XmlAttribute -Element $handler -Name "requireAccess" -Value "Script"
            [void]$handlers.AppendChild($handler)

            Save-XmlDocument -Document $webConfig -Path $webConfigPath
        }

        function Set-FastCgiApplication {
            param(
                [string]$PythonExe,
                [string]$WFastCgiPath,
                [string]$CurrentPath,
                [string]$WsgiHandler,
                [hashtable]$Environment
            )

            $configPath = Join-Path -Path $env:windir -ChildPath "System32\inetsrv\config\applicationHost.config"
            if (-not (Test-Path -LiteralPath $configPath)) {
                throw "applicationHost.config was not found at '$configPath'."
            }

            [xml]$config = Get-Content -LiteralPath $configPath -Raw
            $systemWebServer = $config.SelectSingleNode("/configuration/system.webServer")
            if (-not $systemWebServer) {
                throw "Could not find system.webServer in applicationHost.config."
            }

            $fastCgi = $config.SelectSingleNode("/configuration/system.webServer/fastCgi")
            if (-not $fastCgi) {
                $fastCgi = $config.CreateElement("fastCgi")
                [void]$systemWebServer.AppendChild($fastCgi)
            }

            foreach ($entry in @($fastCgi.SelectNodes("application[@fullPath='$($PythonExe.Replace("'", "&apos;"))']"))) {
                if ($entry.arguments -ne $WFastCgiPath) {
                    [void]$fastCgi.RemoveChild($entry)
                }
            }

            $escapedPython = $PythonExe.Replace("'", "&apos;")
            $escapedWFastCgi = $WFastCgiPath.Replace("'", "&apos;")
            $application = $fastCgi.SelectSingleNode("application[@fullPath='$escapedPython' and @arguments='$escapedWFastCgi']")
            if (-not $application) {
                $application = $config.CreateElement("application")
                Set-XmlAttribute -Element $application -Name "fullPath" -Value $PythonExe
                Set-XmlAttribute -Element $application -Name "arguments" -Value $WFastCgiPath
                Set-XmlAttribute -Element $application -Name "signalBeforeTerminateSeconds" -Value "30"
                [void]$fastCgi.AppendChild($application)
            }

            Set-XmlAttribute -Element $application -Name "maxInstances" -Value "1"
            Set-XmlAttribute -Element $application -Name "instanceMaxRequests" -Value "10000"
            Set-XmlAttribute -Element $application -Name "activityTimeout" -Value "120"
            Set-XmlAttribute -Element $application -Name "requestTimeout" -Value "120"

            $environmentVariables = $application.SelectSingleNode("environmentVariables")
            if (-not $environmentVariables) {
                $environmentVariables = $config.CreateElement("environmentVariables")
                [void]$application.AppendChild($environmentVariables)
            }

            $desiredEnvironment = @{
                PYTHONPATH = $CurrentPath
                WSGI_HANDLER = $WsgiHandler
            }
            foreach ($key in $Environment.Keys) {
                $desiredEnvironment[$key] = $Environment[$key]
            }

            foreach ($key in $desiredEnvironment.Keys) {
                $variable = $environmentVariables.SelectSingleNode("environmentVariable[@name='$key']")
                if (-not $variable) {
                    $variable = $config.CreateElement("environmentVariable")
                    Set-XmlAttribute -Element $variable -Name "name" -Value $key
                    [void]$environmentVariables.AppendChild($variable)
                }
                Set-XmlAttribute -Element $variable -Name "value" -Value $desiredEnvironment[$key]
            }

            Save-XmlDocument -Document $config -Path $configPath
        }

        function Set-SiteHandlerMapping {
            param(
                [string]$SiteName,
                [string]$PythonExe,
                [string]$WFastCgiPath
            )

            $appcmd = Join-Path -Path $env:windir -ChildPath "System32\inetsrv\appcmd.exe"
            if (-not (Test-Path -LiteralPath $appcmd)) {
                throw "appcmd.exe was not found at '$appcmd'."
            }

            & $appcmd "set" "config" $SiteName "/section:system.webServer/handlers" "/-[name='FlaskHandler']" | Out-Null
            & $appcmd "set" "config" $SiteName "/section:system.webServer/handlers" "/+[name='FlaskHandler',path='*',verb='*',modules='FastCgiModule',scriptProcessor='$PythonExe|$WFastCgiPath',resourceType='Unspecified',requireAccess='Script']" | Out-Null
            if ($LASTEXITCODE -ne 0) {
                throw "Failed to update IIS handler mapping for site '$SiteName'."
            }
        }

        function Ensure-IisAppStarted {
            param([string]$SiteName)

            $sitePath = "IIS:\Sites\$SiteName"
            $appPoolPath = "IIS:\AppPools\$SiteName"

            if (Test-Path -LiteralPath $appPoolPath) {
                $appPool = Get-Item -LiteralPath $appPoolPath
                if ($appPool.state -eq "Started") {
                    Restart-WebItem $appPoolPath
                } else {
                    Start-WebItem $appPoolPath
                }
            }

            if (Test-Path -LiteralPath $sitePath) {
                $site = Get-Item -LiteralPath $sitePath
                if ($site.state -eq "Started") {
                    Restart-WebItem $sitePath
                } else {
                    Start-WebItem $sitePath
                }
            }
        }

        if (-not (Get-Module -ListAvailable -Name WebAdministration)) {
            throw "The WebAdministration PowerShell module is not available."
        }
        Import-Module WebAdministration

        $appRoot = Join-Path -Path $SitesRoot -ChildPath $TargetFolder
        $releaseRoot = Join-Path -Path $appRoot -ChildPath "releases"
        $currentPath = Join-Path -Path $appRoot -ChildPath "current"
        $statePath = Join-Path -Path $appRoot -ChildPath "deployment_state.json"

        if (-not (Test-Path -LiteralPath $releaseRoot)) {
            throw "Release root was not found: $releaseRoot"
        }

        $state = $null
        if (Test-Path -LiteralPath $statePath) {
            $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
        }

        $targetRelease = $Release
        if ([string]::IsNullOrWhiteSpace($targetRelease)) {
            if ($state -and $state.PreviousRelease) {
                $targetRelease = $state.PreviousRelease
            } else {
                $available = @(Get-ChildItem -LiteralPath $releaseRoot -Directory | Sort-Object Name -Descending)
                if ($available.Count -lt 2) {
                    throw "No previous release is available for rollback."
                }
                $targetRelease = $available[1].Name
            }
        }

        $targetReleasePath = Join-Path -Path $releaseRoot -ChildPath $targetRelease
        if (-not (Test-Path -LiteralPath $targetReleasePath)) {
            throw "Requested rollback release was not found: $targetReleasePath"
        }

        $currentRelease = if ($state) { $state.CurrentRelease } else { $null }
        New-Junction -Path $currentPath -Target $targetReleasePath

        $siteName = if ($state -and $state.SiteName) { $state.SiteName } else { $TargetFolder }
        $wsgiHandler = if ($state -and $state.WsgiHandler) { $state.WsgiHandler } else { "app.app" }
        $sharedRoot = Join-Path -Path $appRoot -ChildPath "shared"
        New-Item -ItemType Directory -Force -Path `
            $sharedRoot, `
            (Join-Path -Path $sharedRoot -ChildPath "assets"), `
            (Join-Path -Path $sharedRoot -ChildPath "preview_assets"), `
            (Join-Path -Path $sharedRoot -ChildPath "draft_assets"), `
            (Join-Path -Path $sharedRoot -ChildPath "uploads"), `
            (Join-Path -Path $sharedRoot -ChildPath "data"), `
            (Join-Path -Path $sharedRoot -ChildPath "logs"), `
            (Join-Path -Path $sharedRoot -ChildPath "backups") | Out-Null
        $environment = @{
            DATABASE_PATH = Join-Path -Path (Join-Path -Path $sharedRoot -ChildPath "data") -ChildPath "design-atlas.sqlite3"
            ASSET_ROOT = Join-Path -Path $sharedRoot -ChildPath "assets"
            PREVIEW_ASSETS_ROOT = Join-Path -Path $sharedRoot -ChildPath "preview_assets"
            DRAFT_ASSETS_ROOT = Join-Path -Path $sharedRoot -ChildPath "draft_assets"
            UPLOAD_FOLDER = Join-Path -Path $sharedRoot -ChildPath "uploads"
            LOG_ROOT = Join-Path -Path $sharedRoot -ChildPath "logs"
            APP_ENV = "production"
            FLASK_DEBUG = "0"
            RAG_SEARCH_FALLBACK_MODE = "keyword_on_unavailable"
        }
        if ($state -and $state.FfmpegBinary) {
            $environment['FFMPEG_BINARY'] = $state.FfmpegBinary
            $environment['PATH'] = (Split-Path $state.FfmpegBinary -Parent) + ';' + [Environment]::ExpandEnvironmentVariables([Environment]::GetEnvironmentVariable('Path', 'Machine'))
        }
        $pythonExe = Join-Path -Path $currentPath -ChildPath ".venv\Scripts\python.exe"
        $wfastCgiPath = Join-Path -Path $currentPath -ChildPath ".venv\Lib\site-packages\wfastcgi.py"
        if (-not (Test-Path -LiteralPath $pythonExe)) {
            throw "Rolled back release is missing venv Python: $pythonExe"
        }
        if (-not (Test-Path -LiteralPath $wfastCgiPath)) {
            throw "Rolled back release is missing wfastcgi.py: $wfastCgiPath"
        }

        Set-WebConfigFastCgiPaths -CurrentPath $currentPath -PythonExe $pythonExe -WFastCgiPath $wfastCgiPath -WsgiHandler $wsgiHandler -Environment $environment
        Set-FastCgiApplication -PythonExe $pythonExe -WFastCgiPath $wfastCgiPath -CurrentPath $currentPath -WsgiHandler $wsgiHandler -Environment $environment
        Set-SiteHandlerMapping -SiteName $siteName -PythonExe $pythonExe -WFastCgiPath $wfastCgiPath

        if (Test-Path -LiteralPath "IIS:\Sites\$siteName") {
            Set-ItemProperty -LiteralPath "IIS:\Sites\$siteName" -Name physicalPath -Value $currentPath
        }
        Ensure-IisAppStarted -SiteName $siteName

        $newState = [ordered]@{
            AppRoot = $appRoot
            SharedRoot = Join-Path -Path $appRoot -ChildPath "shared"
            ReleaseRoot = $releaseRoot
            CurrentPath = $currentPath
            CurrentRelease = $targetRelease
            PreviousRelease = $currentRelease
            SiteName = $siteName
            Port = if ($state) { $state.Port } else { 0 }
            WsgiHandler = $wsgiHandler
            PythonExe = $pythonExe
            WFastCgiPath = $wfastCgiPath
            FfmpegBinary = if ($state) { $state.FfmpegBinary } else { $null }
            RolledBackAt = (Get-Date).ToString("o")
        }
        $newState | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $statePath -Encoding UTF8

        [pscustomobject]$newState
    } -ArgumentList $TargetFolder, $Release, $SitesRoot
} finally {
    if ($session) {
        Remove-PSSession -Session $session
    }
}
