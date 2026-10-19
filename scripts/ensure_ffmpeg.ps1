[CmdletBinding()]
param(
    [string]$InstallRoot,
    [string]$PackageManifest,
    [string]$ArchivePath,
    [ValidateSet("Machine", "Process")][string]$PathScope = "Machine",
    [switch]$CheckOnly
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
if (-not $InstallRoot) { $InstallRoot = Join-Path $env:ProgramFiles "DesignAtlas\ffmpeg" }
if (-not $PackageManifest) { $PackageManifest = Join-Path $PSScriptRoot "ffmpeg-package.json" }

function Invoke-FfmpegFileOperation {
    param([scriptblock]$Operation)
    for ($attempt = 0; ; $attempt++) {
        try { return (& $Operation) } catch {
            $exception = $_.Exception
            $sharingViolation = $false
            while ($exception) {
                if (($exception.HResult -band 0xFFFF) -in @(32, 33)) { $sharingViolation = $true }
                $exception = $exception.InnerException
            }
            if (-not $sharingViolation -or $attempt -ge 5) { throw }
            Start-Sleep -Milliseconds 500
        }
    }
}

function Install-FfmpegArchive {
    param([string]$Archive, [string]$Destination)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [IO.Compression.ZipFile]::OpenRead($Archive)
    try {
        $binaries = @($zip.Entries | Where-Object { $_.FullName -match '(^|/)bin/ffmpeg\.exe$' })
        if ($binaries.Count -ne 1) { throw 'Expected exactly one ffmpeg.exe in the package.' }
        $bin = Join-Path $Destination 'bin'
        New-Item -ItemType Directory -Path $bin -Force | Out-Null
        # No package-directory move, and no unused ffprobe/ffplay executables.
        $executable = Join-Path $bin 'ffmpeg.exe'
        [IO.Compression.ZipFileExtensions]::ExtractToFile($binaries[0], $executable)
        $prefix = $binaries[0].FullName.Substring(0, $binaries[0].FullName.Length - 'bin/ffmpeg.exe'.Length)
        foreach ($entry in $zip.Entries) {
            if ($entry.FullName -eq ($prefix + 'LICENSE') -or $entry.FullName -eq ($prefix + 'README.txt')) {
                [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $Destination $entry.Name))
            }
        }
    } finally { $zip.Dispose() }
}

function Remove-FfmpegTemporaryFolder {
    param([string]$Path, [string]$Parent)
    $resolved = [IO.Path]::GetFullPath($Path)
    $allowedParent = [IO.Path]::GetFullPath($Parent).TrimEnd('\') + '\'
    if (-not $resolved.StartsWith($allowedParent, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to remove a folder outside FFmpeg staging: $resolved"
    }
    try {
        Invoke-FfmpegFileOperation {
            if (Test-Path -LiteralPath $resolved) { Remove-Item -LiteralPath $resolved -Recurse -Force }
        }
    } catch {
        # Temporary files must not mask the install/probe result or interrupt a working deployment.
        Write-Warning "FFmpeg temporary cleanup deferred for '$resolved': $($_.Exception.Message)"
    }
}

function Invoke-FfmpegProbe {
    param([string]$Executable, [string[]]$Arguments)
    $start = New-Object Diagnostics.ProcessStartInfo
    $start.FileName = $Executable
    $start.Arguments = ($Arguments | ForEach-Object { '"' + $_.Replace('"', '\"') + '"' }) -join ' '
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $process = New-Object Diagnostics.Process
    $process.StartInfo = $start
    try {
        [void]$process.Start()
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit(30000)) {
            $process.Kill()
            $process.WaitForExit()
            throw "FFmpeg check timed out: $Executable"
        }
        $output = $stdout.Result
        $errors = $stderr.Result
        if ($process.ExitCode -ne 0) { throw "FFmpeg check failed: $errors" }
        return $output
    } finally { $process.Dispose() }
}

function Test-FfmpegRuntime {
    param([string]$Executable)
    if (-not $Executable -or -not (Test-Path -LiteralPath $Executable -PathType Leaf)) { return $null }
    $temporaryRoot = [IO.Path]::GetTempPath()
    $probe = Join-Path $temporaryRoot ("design-atlas-ffmpeg-probe-" + [guid]::NewGuid().ToString('N'))
    try {
        New-Item -ItemType Directory -Path $probe | Out-Null
        $version = Invoke-FfmpegProbe $Executable @('-version')
        $video = Join-Path $probe 'probe.mp4'
        $poster = Join-Path $probe 'probe.webp'
        Invoke-FfmpegProbe $Executable @('-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=32x24:rate=12',
            '-frames:v', '1', '-an', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-fpsmax', '24', '-movflags', '+faststart', $video) | Out-Null
        Invoke-FfmpegProbe $Executable @('-nostdin', '-v', 'error', '-i', $video, '-frames:v', '1', '-c:v', 'libwebp', $poster) | Out-Null
        if ((Get-Item -LiteralPath $video).Length -eq 0 -or (Get-Item -LiteralPath $poster).Length -eq 0) {
            throw 'FFmpeg produced empty media.'
        }
        return ($version -split "`r?`n")[0]
    } catch {
        Write-Host "FFmpeg candidate unavailable: $Executable ($($_.Exception.Message))"
        return $null
    } finally { Remove-FfmpegTemporaryFolder -Path $probe -Parent $temporaryRoot }
}

if ($PathScope -eq 'Machine' -and -not $CheckOnly) {
    $principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Run FFmpeg provisioning as administrator to install under Program Files and update machine PATH.'
    }
}
$package = Get-Content -LiteralPath $PackageManifest -Raw | ConvertFrom-Json
if ($package.version -notmatch '^\d+\.\d+(\.\d+)?$' -or $package.sha256 -notmatch '^[a-fA-F0-9]{64}$' -or
    ([uri]$package.url).Scheme -ne 'https') { throw 'Invalid pinned FFmpeg package manifest.' }
$InstallRoot = [IO.Path]::GetFullPath($InstallRoot)
$versionRoot = Join-Path $InstallRoot $package.version
$managedBinary = Join-Path $versionRoot 'bin\ffmpeg.exe'
$candidates = @($env:FFMPEG_BINARY, $managedBinary)
$searchPath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
if ($PathScope -eq 'Process') { $searchPath = $env:Path }
foreach ($directory in ($searchPath -split ';')) {
    if (-not [string]::IsNullOrWhiteSpace($directory)) {
        $candidates += Join-Path ([Environment]::ExpandEnvironmentVariables($directory.Trim('"'))) 'ffmpeg.exe'
    }
}
$executable = $null
$version = $null
$installed = $false
foreach ($candidate in ($candidates | Where-Object { $_ } | Select-Object -Unique)) {
    $version = Test-FfmpegRuntime $candidate
    if ($version) { $executable = [IO.Path]::GetFullPath($candidate); break }
}
if (-not $executable) {
    if ($CheckOnly) { throw 'No working FFmpeg installation with H.264 and WebP encoding was found.' }
    New-Item -ItemType Directory -Path $InstallRoot -Force | Out-Null
    $staging = Join-Path $InstallRoot ('.staging-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $staging | Out-Null
    try {
        $archive = Join-Path $staging 'ffmpeg.zip'
        if ($ArchivePath) {
            Copy-Item -LiteralPath $ArchivePath -Destination $archive
        } else {
            Write-Host "Downloading pinned FFmpeg $($package.version)"
            [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
            Invoke-WebRequest -UseBasicParsing -Uri $package.url -OutFile $archive -TimeoutSec 300
        }
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $package.sha256) {
            throw 'FFmpeg archive SHA256 mismatch. Installation stopped.'
        }
        # Never overwrite a loaded or damaged installation. A repair gets its own directory.
        if (Test-Path -LiteralPath $versionRoot) {
            $versionRoot += '-repair-' + [guid]::NewGuid().ToString('N')
        }
        $destination = [IO.Path]::GetFullPath($versionRoot)
        if (-not $destination.StartsWith($InstallRoot.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw 'FFmpeg install path escaped its install root.'
        }
        try {
            Install-FfmpegArchive -Archive $archive -Destination $destination
        } catch {
            throw "FFmpeg extraction to '$destination' failed: $($_.Exception.Message) Check server folder permissions and security-policy logs."
        }
        $executable = Join-Path $destination 'bin\ffmpeg.exe'
        $version = Test-FfmpegRuntime $executable
        if (-not $version) { throw 'Downloaded FFmpeg cannot encode the required H.264 video and WebP poster.' }
        $installed = $true
    } finally { Remove-FfmpegTemporaryFolder -Path $staging -Parent $InstallRoot }
}
$binDirectory = Split-Path $executable -Parent
if (-not $CheckOnly) {
    if ($PathScope -eq 'Machine') {
        $machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
        if (($machinePath -split ';' | ForEach-Object { $_.TrimEnd('\') }) -notcontains $binDirectory.TrimEnd('\')) {
            [Environment]::SetEnvironmentVariable('Path', "$binDirectory;$machinePath", 'Machine')
        }
    }
    if (($env:Path -split ';' | ForEach-Object { $_.TrimEnd('\') }) -notcontains $binDirectory.TrimEnd('\')) {
        $env:Path = "$binDirectory;$env:Path"
    }
    $env:FFMPEG_BINARY = $executable
}
Write-Host "FFmpeg ready: $executable ($version)"
[pscustomobject]@{ Executable = $executable; BinDirectory = $binDirectory; Version = $version; Installed = $installed }
