[CmdletBinding()]
param(
    [ValidateSet("development", "production")][string]$RagEnvironment = "development",
    [string]$TargetFolder,
    [string]$AppPath,
    [string]$SiteName,
    [string]$WsgiHandler = "app.app",
    [string]$FfmpegBinary,
    [int]$Port = 0,
    [switch]$InstallMissingPackages,
    [switch]$EnableCgiFeature,
    [switch]$Force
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
    Read-Host "Press Enter to exit"
    exit 1
}

function Write-Step {
    param([string]$Message)
    Write-Host "==> $Message"
}

function Get-TargetAppPath {
    param(
        [string]$RequestedAppPath,
        [string]$RequestedTargetFolder
    )

    if ($RequestedAppPath) {
        return [System.IO.Path]::GetFullPath($RequestedAppPath)
    }

    if ([string]::IsNullOrWhiteSpace($RequestedTargetFolder)) {
        $scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $PSCommandPath }
        return [System.IO.Path]::GetFullPath((Join-Path -Path $scriptRoot -ChildPath ".."))
    }

    $folderName = $RequestedTargetFolder
    while ([string]::IsNullOrWhiteSpace($folderName)) {
        $folderName = Read-Host "Enter TARGET_FOLDER name for C:\inetpub\sites\<TARGET_FOLDER>"
    }

    $folderName = $folderName.Trim()
    $invalidChars = [System.IO.Path]::GetInvalidFileNameChars()
    if ($folderName.IndexOfAny($invalidChars) -ge 0 -or $folderName.Contains("\") -or $folderName.Contains("/")) {
        throw "TARGET_FOLDER must be a folder name only, not a path: '$folderName'"
    }

    return [System.IO.Path]::GetFullPath((Join-Path -Path "C:\inetpub\sites" -ChildPath $folderName))
}

function Get-TargetSiteName {
    param([string]$RequestedSiteName)

    $name = $RequestedSiteName
    while ([string]::IsNullOrWhiteSpace($name)) {
        $name = Read-Host "Enter a name for the new IIS website"
    }

    $name = $name.Trim()
    if ($name.IndexOfAny([System.IO.Path]::GetInvalidFileNameChars()) -ge 0) {
        throw "Website name contains invalid characters: '$name'"
    }

    return $name
}

function Get-IisBindingPorts {
    $ports = New-Object System.Collections.Generic.HashSet[int]

    if (Get-Command Get-WebBinding -ErrorAction SilentlyContinue) {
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

    return @($ports | Sort-Object)
}

function Get-ListeningTcpPorts {
    $ports = New-Object System.Collections.Generic.HashSet[int]

    if (Get-Command Get-NetTCPConnection -ErrorAction SilentlyContinue) {
        foreach ($connection in @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue)) {
            if ($connection.LocalPort) {
                [void]$ports.Add([int]$connection.LocalPort)
            }
        }

        return @($ports | Sort-Object)
    }

    $result = Invoke-External -FilePath "netstat.exe" -Arguments @("-ano", "-p", "tcp") -AllowFailure
    foreach ($line in ($result.Output -split "`r?`n")) {
        if ($line -match "^\s*TCP\s+\S+:(\d+)\s+\S+\s+LISTENING\s+") {
            [void]$ports.Add([int]$matches[1])
        }
    }

    return @($ports | Sort-Object)
}

function Get-UsedPorts {
    $ports = New-Object System.Collections.Generic.HashSet[int]

    foreach ($port in @(Get-ListeningTcpPorts)) {
        [void]$ports.Add([int]$port)
    }

    foreach ($port in @(Get-IisBindingPorts)) {
        [void]$ports.Add([int]$port)
    }

    return @($ports | Sort-Object)
}

function Write-UsedPorts {
    param([int[]]$UsedPorts)

    Write-Host ""
    Write-Host "Ports currently in use and unavailable:"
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

function Get-TargetPort {
    param(
        [int]$RequestedPort,
        [string]$RequestedSiteName
    )

    $usedPorts = @(Get-UsedPorts)
    Write-UsedPorts -UsedPorts $usedPorts

    if ($RequestedPort -gt 0) {
        $sameSiteBinding = $false
        $otherSiteBinding = $false
        if (Get-Command Get-WebBinding -ErrorAction SilentlyContinue) {
            foreach ($binding in @(Get-WebBinding -Protocol "http" -ErrorAction SilentlyContinue)) {
                $parts = [string]$binding.bindingInformation -split ":"
                $bindingPort = 0
                if ($parts.Count -ge 2 -and [int]::TryParse($parts[1], [ref]$bindingPort) -and $bindingPort -eq $RequestedPort) {
                    if ($binding.ItemXPath -like "*name='$RequestedSiteName'*") {
                        $sameSiteBinding = $true
                    } else {
                        $otherSiteBinding = $true
                    }
                }
            }
        }

        if ($otherSiteBinding -or (($usedPorts -contains $RequestedPort) -and -not $sameSiteBinding)) {
            throw "Requested port $RequestedPort is already in use. Choose an available port."
        }

        return $RequestedPort
    }

    while ($true) {
        $answer = Read-Host "Enter a new available port for this Flask website, for example 8023"
        $selectedPort = 0

        if (-not [int]::TryParse($answer, [ref]$selectedPort) -or $selectedPort -lt 1 -or $selectedPort -gt 65535) {
            Write-Warning "Enter a valid TCP port number between 1 and 65535."
            continue
        }

        if ($usedPorts -contains $selectedPort) {
            Write-Warning "Port $selectedPort is already in use. Choose another port."
            continue
        }

        return $selectedPort
    }
}

function Assert-Administrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)

    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Run this script from an elevated PowerShell prompt."
    }
}

function Import-IisModule {
    if (-not (Get-Module -ListAvailable -Name WebAdministration)) {
        throw "The WebAdministration PowerShell module is not available. Install IIS Management Scripts and Tools, then rerun this script."
    }

    Import-Module WebAdministration
}

function Invoke-External {
    param(
        [Parameter(Mandatory = $true)]
        [string]$FilePath,
        [string[]]$Arguments = @(),
        [switch]$AllowFailure
    )

    $previousErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"

    try {
        $output = & $FilePath @Arguments 2>&1
        $exitCode = $LASTEXITCODE
    } catch {
        $output = $_.Exception.Message
        $exitCode = if ($LASTEXITCODE -ne $null) { $LASTEXITCODE } else { 1 }
    } finally {
        $ErrorActionPreference = $previousErrorActionPreference
    }

    if ($exitCode -ne 0 -and -not $AllowFailure) {
        $joined = ($output | Out-String).Trim()
        throw "Command failed: $FilePath $($Arguments -join ' ')`n$joined"
    }

    [pscustomobject]@{
        ExitCode = $exitCode
        Output = ($output | Out-String).Trim()
    }
}

function Get-VenvPython {
    param([string]$ResolvedAppPath)

    $pythonExe = Join-Path -Path $ResolvedAppPath -ChildPath ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        throw "Virtual environment Python was not found: $pythonExe. Run setup_uv.ps1 for this website root first."
    }

    return (Resolve-Path -LiteralPath $pythonExe).Path
}

function Test-PythonPackage {
    param(
        [string]$PythonExe,
        [string]$PackageName
    )

    $result = Invoke-External -FilePath $PythonExe -Arguments @("-c", "import $PackageName") -AllowFailure
    return $result.ExitCode -eq 0
}

function Install-PythonPackage {
    param(
        [string]$PythonExe,
        [string]$PackageName
    )

    Write-Step "Installing Python package: $PackageName"
    Invoke-External -FilePath $PythonExe -Arguments @("-m", "pip", "install", $PackageName) | Out-Null
}

function Ensure-PythonPackage {
    param(
        [string]$PythonExe,
        [string]$PackageName,
        [switch]$InstallMissing
    )

    if (Test-PythonPackage -PythonExe $PythonExe -PackageName $PackageName) {
        Write-Step "Python package found: $PackageName"
        return
    }

    if ($InstallMissing) {
        Install-PythonPackage -PythonExe $PythonExe -PackageName $PackageName
        if (Test-PythonPackage -PythonExe $PythonExe -PackageName $PackageName) {
            return
        }
    }

    throw "Python package '$PackageName' is not installed. Install it manually or rerun with -InstallMissingPackages."
}

function Get-WFastCgiPath {
    param([string]$PythonExe)

    $result = Invoke-External -FilePath $PythonExe -Arguments @("-c", "import pathlib, wfastcgi; print(pathlib.Path(wfastcgi.__file__).resolve())")
    $path = ($result.Output -split "`r?`n" | Select-Object -First 1).Trim()

    if (-not (Test-Path -LiteralPath $path)) {
        throw "Could not locate wfastcgi.py from the installed wfastcgi package."
    }

    return $path
}

function Enable-IisCgi {
    Write-Step "Checking IIS CGI feature"

    $serverFeature = Get-Command Get-WindowsFeature -ErrorAction SilentlyContinue
    if ($serverFeature) {
        $feature = Get-WindowsFeature -Name Web-CGI
        if ($feature -and -not $feature.Installed) {
            if (-not $EnableCgiFeature) {
                throw "IIS CGI role service is not installed. Rerun with -EnableCgiFeature to install it."
            }

            Install-WindowsFeature -Name Web-CGI -IncludeManagementTools | Out-Null
        }
        return
    }

    $optionalFeature = Get-Command Get-WindowsOptionalFeature -ErrorAction SilentlyContinue
    if ($optionalFeature) {
        $feature = Get-WindowsOptionalFeature -Online -FeatureName IIS-CGI
        if ($feature -and $feature.State -ne "Enabled") {
            if (-not $EnableCgiFeature) {
                throw "IIS CGI feature is not enabled. Rerun with -EnableCgiFeature to enable it."
            }

            Enable-WindowsOptionalFeature -Online -FeatureName IIS-CGI -All -NoRestart | Out-Null
        }
    }
}

function New-AppPyContent {
@'
from flask import Flask

app = Flask(__name__)

@app.route("/")
def home():
    return "Hello, This is the Flask App in IIS Server."

if __name__ == "__main__":
    app.run()
'@
}

function Get-AppCmdPath {
    $path = Join-Path -Path $env:windir -ChildPath "System32\inetsrv\appcmd.exe"
    if (-not (Test-Path -LiteralPath $path)) {
        throw "appcmd.exe was not found at '$path'. Install IIS Management Scripts and Tools, then rerun this script."
    }

    return $path
}

function Save-State {
    param(
        [string]$StatePath,
        [object]$State
    )

    $State | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $StatePath -Encoding UTF8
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

function Set-IisFastCgiApplication {
    param(
        [string]$PythonExe,
        [string]$WFastCgiPath,
        [string]$AppPath,
        [string]$WsgiHandler,
        [hashtable]$Environment
    )

    $configPath = Join-Path -Path $env:windir -ChildPath "System32\inetsrv\config\applicationHost.config"
    if (-not (Test-Path -LiteralPath $configPath)) {
        throw "applicationHost.config was not found at '$configPath'. Install IIS, then rerun this script."
    }

    Write-Step "Configuring dedicated FastCGI application"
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

    $escapedPython = $PythonExe.Replace("'", "&apos;")
    $escapedWFastCgi = $WFastCgiPath.Replace("'", "&apos;")
    foreach ($staleApplication in @($fastCgi.SelectNodes("application[@fullPath='$escapedPython' and @arguments!='$escapedWFastCgi']"))) {
        [void]$fastCgi.RemoveChild($staleApplication)
    }

    $application = $fastCgi.SelectSingleNode("application[@fullPath='$escapedPython' and @arguments='$escapedWFastCgi']")
    $createdApplication = $false

    if (-not $application) {
        $application = $config.CreateElement("application")
        Set-XmlAttribute -Element $application -Name "fullPath" -Value $PythonExe
        Set-XmlAttribute -Element $application -Name "arguments" -Value $WFastCgiPath
        Set-XmlAttribute -Element $application -Name "signalBeforeTerminateSeconds" -Value "30"
        [void]$fastCgi.AppendChild($application)
        $createdApplication = $true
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

    $previousEnvironment = @{}
    foreach ($name in @("PYTHONPATH", "WSGI_HANDLER")) {
        $existing = $environmentVariables.SelectSingleNode("environmentVariable[@name='$name']")
        if ($existing) {
            $previousEnvironment[$name] = $existing.value
        }
    }

    $desiredEnvironment = @{
        PYTHONPATH = $AppPath
        WSGI_HANDLER = $WsgiHandler
    }
    foreach ($key in $Environment.Keys) {
        $desiredEnvironment[$key] = $Environment[$key]
    }

    foreach ($name in $desiredEnvironment.Keys) {
        $variable = $environmentVariables.SelectSingleNode("environmentVariable[@name='$name']")
        if (-not $variable) {
            $variable = $config.CreateElement("environmentVariable")
            Set-XmlAttribute -Element $variable -Name "name" -Value $name
            [void]$environmentVariables.AppendChild($variable)
        }

        Set-XmlAttribute -Element $variable -Name "value" -Value $desiredEnvironment[$name]
    }

    Save-XmlDocument -Document $config -Path $configPath

    [ordered]@{
        FullPath = $PythonExe
        Arguments = $WFastCgiPath
        CreatedApplication = $createdApplication
        PreviousEnvironment = $previousEnvironment
    }
}

function Write-WebConfig {
    param(
        [string]$AppPath,
        [string]$PythonExe,
        [string]$WFastCgiPath,
        [string]$WsgiHandler,
        [hashtable]$Environment
    )

    $scriptProcessor = "$PythonExe|$WFastCgiPath"
    $webConfigPath = Join-Path -Path $AppPath -ChildPath "web.config"

    Write-Step "Writing web.config"
    $settings = [System.Xml.XmlWriterSettings]::new()
    $settings.Encoding = [System.Text.UTF8Encoding]::new($false)
    $settings.Indent = $true

    $document = [System.Xml.XmlDocument]::new()
    $configuration = $document.CreateElement("configuration")
    [void]$document.AppendChild($configuration)

    $appSettings = $document.CreateElement("appSettings")
    [void]$configuration.AppendChild($appSettings)

    $settingsEntries = @(
        @{ Key = "WSGI_HANDLER"; Value = $WsgiHandler },
        @{ Key = "PYTHONPATH"; Value = $AppPath }
    )
    foreach ($key in $Environment.Keys) {
        $settingsEntries += @{ Key = $key; Value = $Environment[$key] }
    }

    foreach ($entry in $settingsEntries) {
        $add = $document.CreateElement("add")
        $add.SetAttribute("key", $entry.Key)
        $add.SetAttribute("value", $entry.Value)
        [void]$appSettings.AppendChild($add)
    }

    $systemWebServer = $document.CreateElement("system.webServer")
    [void]$configuration.AppendChild($systemWebServer)

    $security = $document.CreateElement("security")
    [void]$systemWebServer.AppendChild($security)

    $requestFiltering = $document.CreateElement("requestFiltering")
    [void]$security.AppendChild($requestFiltering)

    $requestLimits = $document.CreateElement("requestLimits")
    $requestLimits.SetAttribute("maxAllowedContentLength", "209715200")
    [void]$requestFiltering.AppendChild($requestLimits)

    $handlers = $document.CreateElement("handlers")
    [void]$systemWebServer.AppendChild($handlers)

    $remove = $document.CreateElement("remove")
    $remove.SetAttribute("name", "FlaskHandler")
    [void]$handlers.AppendChild($remove)

    $addHandler = $document.CreateElement("add")
    $addHandler.SetAttribute("name", "FlaskHandler")
    $addHandler.SetAttribute("path", "*")
    $addHandler.SetAttribute("verb", "*")
    $addHandler.SetAttribute("modules", "FastCgiModule")
    $addHandler.SetAttribute("scriptProcessor", $scriptProcessor)
    $addHandler.SetAttribute("resourceType", "Unspecified")
    $addHandler.SetAttribute("requireAccess", "Script")
    [void]$handlers.AppendChild($addHandler)

    $writer = [System.Xml.XmlWriter]::Create($webConfigPath, $settings)
    try {
        $document.Save($writer)
    } finally {
        $writer.Close()
    }
}

function Configure-IisSite {
    param(
        [string]$SiteName,
        [string]$AppPath,
        [int]$Port
    )

    $sitePath = "IIS:\Sites\$SiteName"
    $appPoolPath = "IIS:\AppPools\$SiteName"
    $state = [ordered]@{
        Version = 1
        CreatedAt = (Get-Date).ToString("o")
        AppPath = $AppPath
        SiteName = $SiteName
        Port = $Port
        SiteExisted = $false
        OriginalPhysicalPath = $null
        OriginalBindings = @()
        CreatedSite = $false
        AddedBinding = $false
        AddedBindingPort = $null
    }

    if (Test-Path -LiteralPath $sitePath) {
        $site = Get-Item -LiteralPath $sitePath
        $state.SiteExisted = $true
        $state.OriginalPhysicalPath = $site.physicalPath
        $state.OriginalBindings = @($site.Bindings.Collection | ForEach-Object { $_.bindingInformation })

        if ($site.physicalPath -ne $AppPath) {
            Write-Step "Updating IIS site physical path: $SiteName"
            Set-ItemProperty -LiteralPath $sitePath -Name physicalPath -Value $AppPath
        }

        $portBindingPattern = "*:${Port}:"
        $hasPortBinding = @($site.Bindings.Collection | Where-Object { $_.protocol -eq "http" -and $_.bindingInformation -like $portBindingPattern }).Count -gt 0
        if (-not $hasPortBinding) {
            Write-Step "Adding IIS site binding: http://*:$Port/"
            New-WebBinding -Name $SiteName -Protocol "http" -IPAddress "*" -Port $Port | Out-Null
            $state.AddedBinding = $true
            $state.AddedBindingPort = $Port
        }
    } else {
        Write-Step "Creating IIS site: $SiteName"
        New-Website -Name $SiteName -PhysicalPath $AppPath -Port $Port -Force | Out-Null
        $state.CreatedSite = $true
    }

    if (-not (Test-Path -LiteralPath $appPoolPath)) {
        Write-Step "Creating IIS application pool: $SiteName"
        New-WebAppPool -Name $SiteName | Out-Null
    }

    Write-Step "Configuring IIS application pool limits"
    Set-ItemProperty -LiteralPath $appPoolPath -Name managedRuntimeVersion -Value ""
    Set-ItemProperty -LiteralPath $appPoolPath -Name processModel.maxProcesses -Value 1
    Set-ItemProperty -LiteralPath $appPoolPath -Name recycling.periodicRestart.time -Value "00:00:00"
    Set-ItemProperty -LiteralPath $sitePath -Name applicationPool -Value $SiteName
    $state.ApplicationPool = $SiteName
    $state.AppPoolMaxProcesses = 1

    return $state
}

function Ensure-IisAppStarted {
    param([string]$SiteName)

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

function Remove-IisHandlerMapping {
    param([object]$State)

    if (-not $State.HandlerName) {
        return
    }

    Write-Step "Removing previous IIS handler mapping: $($State.HandlerName)"
    $appcmd = Get-AppCmdPath
    Invoke-External -FilePath $appcmd -Arguments @(
        "set",
        "config",
        $State.SiteName,
        "/section:system.webServer/handlers",
        "/-[name='$($State.HandlerName)']"
    ) -AllowFailure | Out-Null
}

function Restore-IisFastCgiApplication {
    param([object]$State)

    if (-not $State.FastCgiApplication) {
        return
    }

    $configPath = Join-Path -Path $env:windir -ChildPath "System32\inetsrv\config\applicationHost.config"
    if (-not (Test-Path -LiteralPath $configPath)) {
        throw "applicationHost.config was not found at '$configPath'."
    }

    Write-Step "Restoring previous FastCGI application configuration"
    [xml]$config = Get-Content -LiteralPath $configPath -Raw

    $fullPath = [string]$State.FastCgiApplication.FullPath
    $arguments = [string]$State.FastCgiApplication.Arguments
    $escapedFullPath = $fullPath.Replace("'", "&apos;")
    $escapedArguments = $arguments.Replace("'", "&apos;")
    $application = $config.SelectSingleNode("/configuration/system.webServer/fastCgi/application[@fullPath='$escapedFullPath' and @arguments='$escapedArguments']")

    if (-not $application) {
        return
    }

    if ($State.FastCgiApplication.CreatedApplication) {
        [void]$application.ParentNode.RemoveChild($application)
        Save-XmlDocument -Document $config -Path $configPath
        return
    }

    $environmentVariables = $application.SelectSingleNode("environmentVariables")
    if (-not $environmentVariables) {
        return
    }

    $previousEnvironment = $State.FastCgiApplication.PreviousEnvironment

    foreach ($name in @("PYTHONPATH", "WSGI_HANDLER")) {
        $variable = $environmentVariables.SelectSingleNode("environmentVariable[@name='$name']")
        $previousValue = $null
        if ($previousEnvironment -and $previousEnvironment.PSObject.Properties[$name]) {
            $previousValue = $previousEnvironment.PSObject.Properties[$name].Value
        }

        if ($previousValue -ne $null) {
            if (-not $variable) {
                $variable = $config.CreateElement("environmentVariable")
                Set-XmlAttribute -Element $variable -Name "name" -Value $name
                [void]$environmentVariables.AppendChild($variable)
            }

            Set-XmlAttribute -Element $variable -Name "value" -Value $previousValue
        } elseif ($variable) {
            [void]$environmentVariables.RemoveChild($variable)
        }
    }

    Save-XmlDocument -Document $config -Path $configPath
}

function Restore-IisSite {
    param([object]$State)

    $sitePath = "IIS:\Sites\$($State.SiteName)"

    if ($State.CreatedSite -and (Test-Path -LiteralPath $sitePath)) {
        Write-Step "Removing previous IIS site: $($State.SiteName)"
        Remove-Website -Name $State.SiteName
    } elseif ($State.SiteExisted -and (Test-Path -LiteralPath $sitePath)) {
        if ($State.AddedBinding -and $State.AddedBindingPort) {
            Write-Step "Removing previous IIS site binding: http://*:$($State.AddedBindingPort)/"
            Remove-WebBinding -Name $State.SiteName -Protocol "http" -IPAddress "*" -Port ([int]$State.AddedBindingPort) -ErrorAction SilentlyContinue
        }

        if ($State.OriginalPhysicalPath) {
            Write-Step "Restoring previous IIS site physical path: $($State.SiteName)"
            Set-ItemProperty -LiteralPath $sitePath -Name physicalPath -Value $State.OriginalPhysicalPath
        }

        Write-Step "Restarting IIS site after cleanup: $($State.SiteName)"
        Restart-WebItem $sitePath
    }
}

function Restore-PreviousConfiguration {
    param([string]$StatePath)

    if (-not (Test-Path -LiteralPath $StatePath)) {
        return
    }

    Write-Step "Previous IIS configuration state detected. Restoring before reconfiguring."
    $previousState = Get-Content -LiteralPath $StatePath -Raw | ConvertFrom-Json
    Remove-IisHandlerMapping -State $previousState
    Restore-IisFastCgiApplication -State $previousState
    Restore-IisSite -State $previousState
}

function Set-IisHandlerMapping {
    param(
        [string]$SiteName,
        [string]$PythonExe,
        [string]$WFastCgiPath
    )

    $appcmd = Get-AppCmdPath
    $scriptProcessor = "$PythonExe|$WFastCgiPath"

    Write-Step "Configuring IIS handler mapping at site level"
    Invoke-External -FilePath $appcmd -Arguments @(
        "set",
        "config",
        $SiteName,
        "/section:system.webServer/handlers",
        "/-[name='FlaskHandler']"
    ) -AllowFailure | Out-Null

    Invoke-External -FilePath $appcmd -Arguments @(
        "set",
        "config",
        $SiteName,
        "/section:system.webServer/handlers",
        "/+[name='FlaskHandler',path='*',verb='*',modules='FastCgiModule',scriptProcessor='$scriptProcessor',resourceType='Unspecified',requireAccess='Script']"
    ) | Out-Null
}

function Grant-AppPermissions {
    param(
        [string]$AppPath,
        [string]$SharedRoot
    )

    Write-Step "Granting IIS read/execute permissions"
    Invoke-External -FilePath "icacls.exe" -Arguments @($AppPath, "/grant", "NT AUTHORITY\IUSR:(OI)(CI)(RX)") | Out-Null
    Invoke-External -FilePath "icacls.exe" -Arguments @($AppPath, "/grant", "BUILTIN\IIS_IUSRS:(OI)(CI)(RX)") | Out-Null

    Write-Step "Granting IIS modify permissions on shared runtime folders"
    Invoke-External -FilePath "icacls.exe" -Arguments @($SharedRoot, "/grant", "NT AUTHORITY\IUSR:(OI)(CI)(M)") | Out-Null
    Invoke-External -FilePath "icacls.exe" -Arguments @($SharedRoot, "/grant", "BUILTIN\IIS_IUSRS:(OI)(CI)(M)") | Out-Null
}

function Ensure-SharedFolders {
    param([string]$SharedRoot)

    Write-Step "Ensuring shared folder structure"
    New-Item -ItemType Directory -Force -Path `
        $SharedRoot, `
        (Join-Path -Path $SharedRoot -ChildPath "assets"), `
        (Join-Path -Path $SharedRoot -ChildPath "preview_assets"), `
        (Join-Path -Path $SharedRoot -ChildPath "draft_assets"), `
        (Join-Path -Path $SharedRoot -ChildPath "uploads"), `
        (Join-Path -Path $SharedRoot -ChildPath "data"), `
        (Join-Path -Path $SharedRoot -ChildPath "logs"), `
        (Join-Path -Path $SharedRoot -ChildPath "backups") | Out-Null
}

Assert-Administrator
Import-IisModule

$resolvedAppPath = Get-TargetAppPath -RequestedAppPath $AppPath -RequestedTargetFolder $TargetFolder
$statePath = Join-Path -Path $resolvedAppPath -ChildPath ".flask_iis_configurator_state.json"

if (-not (Test-Path -LiteralPath $resolvedAppPath)) {
    throw "App path does not exist: $resolvedAppPath. Deploy the website files before running this configurator."
}

$appPyPath = Join-Path -Path $resolvedAppPath -ChildPath "app.py"
$createdAppPy = $false
if (-not (Test-Path -LiteralPath $appPyPath)) {
    Write-Step "app.py not found. Writing default app.py"
    New-AppPyContent | Set-Content -LiteralPath $appPyPath -Encoding UTF8
    $createdAppPy = $true
} else {
    Write-Step "Existing app.py found. Leaving it unchanged."
}

if ([string]::IsNullOrWhiteSpace($SiteName) -and -not [string]::IsNullOrWhiteSpace($TargetFolder)) {
    $SiteName = $TargetFolder
}

Restore-PreviousConfiguration -StatePath $statePath

$SiteName = Get-TargetSiteName -RequestedSiteName $SiteName
$Port = Get-TargetPort -RequestedPort $Port -RequestedSiteName $SiteName

Write-Step "Resolving project virtual environment Python"
$pythonExe = Get-VenvPython -ResolvedAppPath $resolvedAppPath
Write-Step "Using venv Python: $pythonExe"

Ensure-PythonPackage -PythonExe $pythonExe -PackageName "flask" -InstallMissing:$InstallMissingPackages
Ensure-PythonPackage -PythonExe $pythonExe -PackageName "wfastcgi" -InstallMissing:$InstallMissingPackages

Enable-IisCgi

$wfastcgiSource = Get-WFastCgiPath -PythonExe $pythonExe
$stableWFastCgiPath = Join-Path -Path $resolvedAppPath -ChildPath ".venv\Lib\site-packages\wfastcgi.py"
if (-not (Test-Path -LiteralPath $stableWFastCgiPath)) {
    throw "Stable wfastcgi.py path was not found: $stableWFastCgiPath"
}

$appWFastCgiPath = $stableWFastCgiPath
$appRoot = if ((Split-Path -Path $resolvedAppPath -Leaf) -eq "current") {
    Split-Path -Path $resolvedAppPath -Parent
} else {
    $resolvedAppPath
}
$sharedRoot = Join-Path -Path $appRoot -ChildPath "shared"
Ensure-SharedFolders -SharedRoot $sharedRoot
if (-not $FfmpegBinary) {
    $FfmpegBinary = (& (Join-Path $PSScriptRoot 'ensure_ffmpeg.ps1')).Executable
}
if (-not (Test-Path -LiteralPath $FfmpegBinary -PathType Leaf)) {
    throw "Configured FFmpeg executable does not exist: $FfmpegBinary"
}
$appEnvironment = @{
    DATABASE_PATH = Join-Path -Path (Join-Path -Path $sharedRoot -ChildPath "data") -ChildPath "design-atlas.sqlite3"
    ASSET_ROOT = Join-Path -Path $sharedRoot -ChildPath "assets"
    DRAFT_ASSETS_ROOT = Join-Path -Path $sharedRoot -ChildPath "draft_assets"
    PREVIEW_ASSETS_ROOT = Join-Path -Path $sharedRoot -ChildPath "preview_assets"
    UPLOAD_FOLDER = Join-Path -Path $sharedRoot -ChildPath "uploads"
    LOG_ROOT = Join-Path -Path $sharedRoot -ChildPath "logs"
    APP_ENV = "production"
    FFMPEG_BINARY = $FfmpegBinary
    PATH = (Split-Path $FfmpegBinary -Parent) + ';' + [Environment]::ExpandEnvironmentVariables([Environment]::GetEnvironmentVariable('Path', 'Machine'))
    RAG_ENVIRONMENT = $RagEnvironment
    RAG_INDEX_WRITER_ENABLED = "false"
    FLASK_DEBUG = "0"
    RAG_SEARCH_FALLBACK_MODE = "keyword_on_unavailable"
}

$legacyAppWFastCgiPath = Join-Path -Path $resolvedAppPath -ChildPath "wfastcgi.py"
if (Test-Path -LiteralPath $legacyAppWFastCgiPath) {
    Write-Step "Removing generated root wfastcgi.py"
    Remove-Item -LiteralPath $legacyAppWFastCgiPath -Force
}

Write-WebConfig -AppPath $resolvedAppPath -PythonExe $pythonExe -WFastCgiPath $appWFastCgiPath -WsgiHandler $WsgiHandler -Environment $appEnvironment

Grant-AppPermissions -AppPath $resolvedAppPath -SharedRoot $sharedRoot

$state = Configure-IisSite -SiteName $SiteName -AppPath $resolvedAppPath -Port $Port
$fastCgiState = Set-IisFastCgiApplication -PythonExe $pythonExe -WFastCgiPath $appWFastCgiPath -AppPath $resolvedAppPath -WsgiHandler $WsgiHandler -Environment $appEnvironment
Set-IisHandlerMapping -SiteName $SiteName -PythonExe $pythonExe -WFastCgiPath $appWFastCgiPath
$state.PythonExe = $pythonExe
$state.WFastCgiSource = $wfastcgiSource
$state.WFastCgiPath = $appWFastCgiPath
$state.WsgiHandler = $WsgiHandler
$state.Environment = $appEnvironment
$state.FastCgiApplication = $fastCgiState
$state.HandlerName = "FlaskHandler"
$state.GeneratedFiles = @("web.config")
if ($createdAppPy) {
    $state.GeneratedFiles += "app.py"
}

Save-State -StatePath $statePath -State $state

Ensure-IisAppStarted -SiteName $SiteName

Write-Host ""
Write-Host "Configured Flask app for IIS."
Write-Host "App path: $resolvedAppPath"
Write-Host "Site: $SiteName"
Write-Host "URL: http://localhost:$Port/"
Write-Host "Rollback state: $statePath"
