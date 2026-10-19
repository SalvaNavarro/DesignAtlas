"""Exercise the staging-to-release script selection without IIS or remoting."""
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which('robocopy'), reason='Windows release copy requires robocopy')
def test_release_contains_rag_runtime_scripts(tmp_path):
    repo = Path(__file__).resolve().parents[2]
    staging = tmp_path / 'staging'
    (staging / 'scripts').mkdir(parents=True)
    for source in (repo / 'scripts').iterdir():
        if source.is_file():
            shutil.copy2(source, staging / 'scripts' / source.name)
    (staging / 'app.py').write_text('# application fixture\n', encoding='utf-8')
    releases = tmp_path / 'releases'
    subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                    str(repo / 'scripts/copy_release.ps1'), '-SourceRoot', str(staging),
                    '-SitesRoot', str(releases), '-TargetFolder', 'test'],
                   check=True, capture_output=True, text=True)
    # Execute the same post-copy block used inside the remote deployment.
    installer = (repo / 'scripts/remote_install.ps1').read_text(encoding='utf-8-sig')
    start = installer.index("        Write-Step 'Copying maintenance scripts into release'")
    end = installer.index('        Invoke-Step -FilePath $setupUv', start)
    harness = tmp_path / 'maintenance.ps1'
    harness.write_text("param($StagingPath, $releasePath)\n$ErrorActionPreference='Stop'\nfunction Write-Step { param($Message) }\n" + installer[start:end], encoding='utf-8')
    subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                    str(harness), str(staging), str(releases / 'test')],
                   check=True, capture_output=True, text=True)
    deployed = releases / 'test' / 'scripts'
    required = {'run_rag_worker.ps1', 'rag_sync.py', 'rag_ingest.py'}
    assert required <= {file.name for file in deployed.iterdir()}
    for name in required:
        assert (deployed / name).read_bytes() == (repo / 'scripts' / name).read_bytes()
    assert not (deployed / 'remote_install.ps1').exists()
