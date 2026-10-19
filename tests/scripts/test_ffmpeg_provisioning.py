"""Run the provisioner's failure paths without touching machine PATH or IIS."""
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
POWERSHELL = shutil.which("powershell.exe")
pytestmark = pytest.mark.skipif(not POWERSHELL, reason="Windows PowerShell is required")


def run_provisioner(tmp_path, *arguments):
    environment = dict(os.environ)
    environment.pop("FFMPEG_BINARY", None)
    # Hide installed candidates so tests exercise missing/install behavior.
    environment["PATH"] = str(tmp_path / "empty-bin")
    return subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                           str(ROOT / "scripts/ensure_ffmpeg.ps1"), "-PathScope", "Process",
                           "-InstallRoot", str(tmp_path / "install"), *arguments],
                          env=environment, capture_output=True, text=True, timeout=60)


def test_check_only_reports_missing_without_creating_installation(tmp_path):
    result = run_provisioner(tmp_path, "-CheckOnly")
    assert result.returncode != 0
    assert "No working FFmpeg installation" in result.stderr
    assert not (tmp_path / "install").exists()


def test_bad_checksum_stops_before_extraction_and_cleans_staging(tmp_path):
    archive = tmp_path / "bad.zip"
    archive.write_bytes(b"not the pinned package")
    result = run_provisioner(tmp_path, "-ArchivePath", str(archive))
    assert result.returncode != 0
    assert "SHA256 mismatch" in result.stderr
    assert list((tmp_path / "install").iterdir()) == []


def test_invalid_pin_rejected_before_installation(tmp_path):
    manifest = tmp_path / "package.json"
    manifest.write_text(json.dumps({"version": "../../escape", "sha256": "0" * 64,
                                    "url": "https://example.com/ffmpeg.zip"}))
    result = run_provisioner(tmp_path, "-PackageManifest", str(manifest))
    assert result.returncode != 0
    assert "Invalid pinned FFmpeg package manifest" in result.stderr
    assert not (tmp_path / "install").exists()


def test_matching_checksum_with_invalid_package_cleans_staging(tmp_path):
    import hashlib
    import zipfile
    archive = tmp_path / "empty.zip"
    with zipfile.ZipFile(archive, "w") as output:
        output.writestr("README.txt", "No encoder included")
    manifest = tmp_path / "package.json"
    manifest.write_text(json.dumps({"version": "9.0.2", "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                                    "url": "https://example.com/ffmpeg.zip"}))
    result = run_provisioner(tmp_path, "-PackageManifest", str(manifest), "-ArchivePath", str(archive))
    assert result.returncode != 0
    assert "Expected exactly one ffmpeg.exe" in result.stderr
    assert list((tmp_path / "install").iterdir()) == []


@pytest.mark.parametrize("mode", ["download", "offline", "installed", "bad_hash", "blocked", "remote_error"])
def test_workstation_stages_verified_archive_without_server_download(tmp_path, mode):
    import hashlib
    archive = tmp_path / "supplied.zip"
    archive.write_bytes(b"pinned test archive")
    manifest = tmp_path / "package.json"
    manifest.write_text(json.dumps({"version": "9.0.2", "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                                    "url": "https://example.com/ffmpeg.zip"}))
    remote = tmp_path / "remote"
    (remote / "scripts").mkdir(parents=True)
    (remote / "scripts/ensure_ffmpeg.ps1").write_text(
        "param([switch]$CheckOnly)\n"
        "if (-not $CheckOnly) { throw 'Server download forbidden: 403' }\n"
        + ("[pscustomobject]@{Executable='existing.exe'}" if mode == "installed" else
           "throw 'Access denied probing server'" if mode == "remote_error" else
           "throw 'No working FFmpeg installation with H.264 and WebP encoding was found.'"))
    harness = tmp_path / "harness.ps1"
    harness.write_text(r'''param($Helper, $Manifest, $Local, $Remote, $Archive, $Mode)
$ErrorActionPreference = 'Stop'
function Invoke-Command { param($Session, $ScriptBlock, [object[]]$ArgumentList) & $ScriptBlock @ArgumentList }
function Invoke-WebRequest {
    param([switch]$UseBasicParsing, $Uri, $OutFile, $TimeoutSec)
    if ($Mode -eq 'blocked') { throw '403 Forbidden on workstation' }
    if ($Mode -ne 'download' -and $Mode -ne 'bad_hash') { throw 'Unexpected download' }
    $bytes = if ($Mode -eq 'bad_hash') { 'corrupt' } else { 'pinned test archive' }
    [IO.File]::WriteAllText($OutFile, $bytes)
}
function Copy-Item {
    param($LiteralPath, $Destination, $ToSession, [switch]$Force)
    if ((Get-FileHash $LiteralPath).Hash -ne (Get-Content $Manifest -Raw | ConvertFrom-Json).sha256) {
        throw 'Transferred unverified archive'
    }
    [IO.File]::Copy($LiteralPath, $Destination, $true)
}
$argsForHelper = @{ Session='mock'; PackageManifest=$Manifest; LocalStagingPath=$Local; RemoteStagingPath=$Remote }
if ($Mode -eq 'offline') { $argsForHelper.ArchivePath = $Archive }
& $Helper @argsForHelper
''')
    result = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(harness),
                             str(ROOT / "scripts/stage_ffmpeg.ps1"), str(manifest), str(tmp_path),
                             str(remote), str(archive), mode], capture_output=True, text=True, timeout=30)
    if mode in ("bad_hash", "blocked", "remote_error"):
        assert result.returncode != 0
        assert {"bad_hash": "SHA256 mismatch", "blocked": "403", "remote_error": "Access denied"}[mode] in result.stderr
        assert not (remote / "ffmpeg.zip").exists()
    else:
        assert result.returncode == 0, result.stderr
        assert (remote / "ffmpeg.zip").exists() == (mode != "installed")


@pytest.mark.parametrize("persistent", [False, True])
def test_cleanup_handles_locked_executable(tmp_path, persistent):
    folder = tmp_path / "staging"
    folder.mkdir()
    (folder / "ffmpeg.exe").write_bytes(b"locked fixture")
    harness = tmp_path / "locked.ps1"
    harness.write_text(r"""param($Script, $Folder, $Parent, $Persistent)
$ErrorActionPreference = 'Stop'
$ast = [Management.Automation.Language.Parser]::ParseFile($Script, [ref]$null, [ref]$null)
$ast.FindAll({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst]}, $false) |
    ForEach-Object { Invoke-Expression $_.Extent.Text }
$script:attempts = 0
function Remove-Item {
    param($LiteralPath, [switch]$Recurse, [switch]$Force)
    $script:attempts++
    $lock = $null
    try {
        if ($script:attempts -eq 1 -or $Persistent -eq 'yes') {
            $lock = [IO.File]::Open((Join-Path $LiteralPath 'ffmpeg.exe'), 'Open', 'Read', 'None')
        }
        Microsoft.PowerShell.Management\Remove-Item -LiteralPath $LiteralPath -Recurse -Force
    } finally { if ($lock) { $lock.Dispose() } }
}
Remove-FfmpegTemporaryFolder -Path $Folder -Parent $Parent
if ($Persistent -eq 'no' -and (Test-Path $Folder)) { throw 'Transient lock prevented cleanup' }
""")
    result = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(harness),
                             str(ROOT / "scripts/ensure_ffmpeg.ps1"), str(folder), str(tmp_path),
                             "yes" if persistent else "no"], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    if persistent:
        assert "cleanup" in result.stdout.lower()
        assert (folder / "ffmpeg.exe").exists()
    else:
        assert not folder.exists()


def test_archive_installs_only_runtime_and_not_auxiliary_executables(tmp_path):
    import zipfile
    archive = tmp_path / "package.zip"
    with zipfile.ZipFile(archive, "w") as output:
        for name in ("bin/ffmpeg.exe", "bin/ffprobe.exe", "bin/ffplay.exe", "LICENSE", "README.txt"):
            output.writestr("package/" + name, name.encode())
        output.writestr("package/../../escape.txt", b"must not extract")
    harness = tmp_path / "extract.ps1"
    harness.write_text(r"""param($Script, $Archive, $Destination)
$ErrorActionPreference = 'Stop'
$ast = [Management.Automation.Language.Parser]::ParseFile($Script, [ref]$null, [ref]$null)
$ast.FindAll({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst]}, $false) |
    ForEach-Object { Invoke-Expression $_.Extent.Text }
Install-FfmpegArchive -Archive $Archive -Destination $Destination
""")
    destination = tmp_path / "install"
    result = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(harness),
                             str(ROOT / "scripts/ensure_ffmpeg.ps1"), str(archive), str(destination)],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert sorted(str(p.relative_to(destination)).replace("\\", "/") for p in destination.rglob("*") if p.is_file()) == [
        "LICENSE", "README.txt", "bin/ffmpeg.exe"]
    assert (destination / "bin/ffmpeg.exe").read_bytes() == b"bin/ffmpeg.exe"
    assert not (tmp_path / "escape.txt").exists()
