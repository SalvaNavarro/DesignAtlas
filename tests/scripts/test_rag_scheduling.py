"""Exercise schedule registration with fake Windows/remote boundaries."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which('powershell'), reason='Windows PowerShell is required')
def test_registration_builds_one_nightly_nonoverlapping_job(tmp_path):
    repo = Path(__file__).resolve().parents[2]
    root = tmp_path / 'sites' / 'design-atlas'
    for name in ('current/scripts/run_rag_worker.ps1', 'shared/config/rag-worker.json',
                 'shared/logs/azure_resources/preflight.json'):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    harness = tmp_path / 'schedule.ps1'
    harness.write_text(r'''
param($RegistrationScript, $Sites)
$ErrorActionPreference = 'Stop'
function Invoke-Command { param($ComputerName, $ScriptBlock, $ArgumentList) & $ScriptBlock @ArgumentList }
function New-ScheduledTaskAction { param($Execute, $Argument) @{ Execute=$Execute; Argument=$Argument } }
function New-ScheduledTaskTrigger { param([switch]$Daily, $At) @{ Daily=[bool]$Daily; At=$At.ToString('HH:mm') } }
function New-ScheduledTaskPrincipal { param($UserId, $RunLevel) @{ UserId=$UserId; RunLevel=$RunLevel } }
function New-ScheduledTaskSettingsSet { param([switch]$StartWhenAvailable, $MultipleInstances, $ExecutionTimeLimit) @{ MultipleInstances=$MultipleInstances; CatchUp=[bool]$StartWhenAvailable } }
function Register-ScheduledTask {
    param($TaskName, $Action, $Trigger, $Principal, $Settings, $Description, [switch]$Force)
    $global:CapturedJob = @{ Name=$TaskName; Action=$Action; Trigger=$Trigger; Settings=$Settings; Description=$Description }
}
& $RegistrationScript -ComputerName 'test-server' -SitesRoot $Sites -At '03:15' | Out-Null
$global:CapturedJob | ConvertTo-Json -Depth 5 -Compress
''', encoding='utf-8')
    result = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(harness),
                             str(repo / 'scripts/register_rag_task.ps1'), str(tmp_path / 'sites')],
                            capture_output=True, text=True, check=True)
    job = json.loads(result.stdout.strip().splitlines()[-1])
    assert job['Trigger'] == {'Daily': True, 'At': '03:15'}
    assert job['Settings']['MultipleInstances'] == 'IgnoreNew'
    assert job['Settings']['CatchUp'] is True
    assert 'run_rag_worker.ps1' in job['Action']['Argument']
    assert 'Reconcile' not in job['Action']['Argument']
    assert 'requires user approval' in job['Description']
