[CmdletBinding()]
param(
    [Parameter(Mandatory)]$Session,
    [Parameter(Mandatory)][string]$RemoteStagingPath,
    [Parameter(Mandatory)][string]$LocalStagingPath,
    [Parameter(Mandatory)][string]$PackageManifest,
    [string]$ArchivePath
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$ready = Invoke-Command -Session $Session -ScriptBlock {
    param($StagingPath)
    try {
        $runtime = & (Join-Path $StagingPath 'scripts\ensure_ffmpeg.ps1') -CheckOnly
        if (-not $runtime.Executable) { throw 'FFmpeg check did not return an executable.' }
        return $true
    } catch {
        if ($_.Exception.Message -eq 'No working FFmpeg installation with H.264 and WebP encoding was found.') {
            return $false
        }
        throw
    }
} -ArgumentList $RemoteStagingPath
if ($ready) { return }

$package = Get-Content -LiteralPath $PackageManifest -Raw | ConvertFrom-Json
if ($package.version -notmatch '^\d+\.\d+(\.\d+)?$' -or $package.sha256 -notmatch '^[a-fA-F0-9]{64}$' -or
    ([uri]$package.url).Scheme -ne 'https') { throw 'Invalid pinned FFmpeg package manifest.' }
if ($ArchivePath) {
    $archive = (Resolve-Path -LiteralPath $ArchivePath).Path
} else {
    $archive = Join-Path $LocalStagingPath 'ffmpeg.zip'
    Write-Host "Downloading pinned FFmpeg $($package.version) on the deployment workstation"
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    try {
        Invoke-WebRequest -UseBasicParsing -Uri $package.url -OutFile $archive -TimeoutSec 300
    } catch {
        throw "Workstation FFmpeg download failed: $($_.Exception.Message) Supply the pinned ZIP using -FfmpegArchivePath or FFMPEG_ARCHIVE_PATH."
    }
}
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $package.sha256) {
    throw 'FFmpeg archive SHA256 mismatch. Transfer stopped.'
}
Write-Host 'Copying verified FFmpeg archive through the deployment remoting session'
Copy-Item -LiteralPath $archive -Destination (Join-Path $RemoteStagingPath 'ffmpeg.zip') -ToSession $Session -Force
