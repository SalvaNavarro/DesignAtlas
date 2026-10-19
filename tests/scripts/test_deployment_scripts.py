"""Smoke tests for deployment PowerShell scripts.

These tests validate the key deployment contract in script text:
the shared folder structure and the Flask environment variables that must be
written during install, configuration, and rollback.
"""

import json
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_ROOT = REPO_ROOT / "scripts"


def _read_script(name: str) -> str:
    return (SCRIPTS_ROOT / name).read_text(encoding="utf-8")


def test_flask_app_configurator_creates_required_shared_folders():
    """The IIS configurator should ensure the full shared folder structure exists."""

    script = _read_script("flask_app_configurator.ps1")

    for folder in ("assets", "preview_assets", "draft_assets", "uploads", "data", "logs", "backups"):
        assert f'ChildPath "{folder}"' in script


def test_flask_app_configurator_sets_required_environment_variables():
    """The IIS configurator should publish the full Flask runtime environment."""

    script = _read_script("flask_app_configurator.ps1")

    for key in (
        "DATABASE_PATH",
        "ASSET_ROOT",
        "PREVIEW_ASSETS_ROOT",
        "DRAFT_ASSETS_ROOT",
        "UPLOAD_FOLDER",
        "LOG_ROOT",
        "APP_ENV",
    ):
        assert f"{key} =" in script

    assert 'APP_ENV = "production"' in script


def test_flask_app_configurator_grants_shared_runtime_write_permissions():
    """IIS needs write access to shared runtime folders for logs, DB, and uploads."""

    script = _read_script("flask_app_configurator.ps1")

    assert "Grant-AppPermissions -AppPath $resolvedAppPath -SharedRoot $sharedRoot" in script
    assert '@($SharedRoot, "/grant", "NT AUTHORITY\\IUSR:(OI)(CI)(M)")' in script
    assert '@($SharedRoot, "/grant", "BUILTIN\\IIS_IUSRS:(OI)(CI)(M)")' in script


def test_flask_app_configurator_starts_site_and_app_pool_after_configuring():
    """Deploy configuration should leave both IIS runtime components started."""

    script = _read_script("flask_app_configurator.ps1")

    assert "function Ensure-IisAppStarted" in script
    assert 'Start-WebItem $appPoolPath' in script
    assert 'Restart-WebItem $appPoolPath' in script
    assert 'Start-WebItem $sitePath' in script
    assert 'Restart-WebItem $sitePath' in script
    assert "Ensure-IisAppStarted -SiteName $SiteName" in script


def test_flask_app_configurator_sets_loader_upload_request_limit():
    """Generated IIS web.config should allow large multipart loader submissions."""

    script = _read_script("flask_app_configurator.ps1")

    assert '$requestFiltering = $document.CreateElement("requestFiltering")' in script
    assert '$requestLimits = $document.CreateElement("requestLimits")' in script
    assert '$requestLimits.SetAttribute("maxAllowedContentLength", "209715200")' in script


def test_remote_install_creates_and_exports_new_shared_paths():
    """Remote installs should create and export preview/upload paths for Flask."""

    script = _read_script("remote_install.ps1")

    assert 'ChildPath "preview_assets"' in script
    assert 'ChildPath "draft_assets"' in script
    assert 'ChildPath "uploads"' in script
    assert '$env:PREVIEW_ASSETS_ROOT = $previewAssetsRoot' in script
    assert '$env:DRAFT_ASSETS_ROOT = $draftAssetsRoot' in script
    assert '$env:UPLOAD_FOLDER = $uploadFolder' in script
    assert '$env:APP_ENV = "production"' in script


def test_remote_install_supports_manifest_port():
    """The manifest should be able to control the IIS port unless -Port is passed."""

    manifest = json.loads((REPO_ROOT / 'deployment-manifest.json').read_text(encoding='utf-8'))
    script = _read_script("remote_install.ps1")

    assert manifest['port']['development'] == 8024
    assert manifest['port']['production'] == 8023
    assert 'Resolve-ManifestEnvironmentValue -Manifest $manifest -PropertyName "port" -SelectedEnvironment $Environment' in script
    assert "deployment-manifest.json port must be a TCP port between 1 and 65535." in script
    assert 'Write-Host "Using IIS port $Port from $portSource"' in script


def test_makefile_passes_deployment_environment_to_remote_scripts():
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")

    assert "remote_install.ps1 -Environment development" in makefile
    assert "remote_install.ps1 -Environment development -DeploySeed" in makefile
    assert "remote_rollback.ps1 -Environment development" in makefile
    assert "remote_install.ps1 -Environment production" in makefile
    assert "remote_install.ps1 -Environment production -DeploySeed" in makefile
    assert "remote_rollback.ps1 -Environment production" in makefile


def test_remote_install_supports_seeded_shared_content_deployment():
    """Seeded deploys should visibly guard and overwrite server web content."""

    script = _read_script("remote_install.ps1")

    assert "[switch]$DeploySeed" in script
    assert (
        "Are you sure you want to overwrite the existing assets and database from the server? "
        "This will delete all existing web content. (Y/N)"
    ) in script
    assert "local.sqlite3" in script
    assert "design-atlas.sqlite3" in script
    assert "design-atlas_seed_backup_$Timestamp.sqlite3" in script

    for folder in ("assets", "preview_assets", "draft_assets", "uploads"):
        assert f'"{folder}"' in script

    assert "Sync-SeedSharedFolder" in script
    assert "$assetRoot" in script
    assert "$previewAssetsRoot" in script
    assert "$draftAssetsRoot" in script
    assert "$uploadFolder" in script


def test_remote_install_starts_site_and_app_pool_after_deploy_seed():
    """Seeded deploys should not leave IIS stopped after shared content overwrite."""

    script = _read_script("remote_install.ps1")

    assert "function Ensure-IisAppStarted" in script
    assert "function Ensure-IisAppStopped" in script
    assert "Deploy-seed failed; attempting to restart IIS runtime before exiting" in script
    assert 'Start-WebItem $appPoolPath' in script
    assert 'Restart-WebItem $appPoolPath' in script
    assert 'Start-WebItem $sitePath' in script
    assert 'Restart-WebItem $sitePath' in script
    assert "IIS app pool already stopped before shared content overwrite" in script
    assert "Ensure-IisAppStopped -SiteName $seedSiteName" in script
    assert "Ensure-IisAppStarted -SiteName $resolvedSiteName" in script
    assert "Stopping IIS app pool before shared content overwrite" in script


def test_copy_release_excludes_seed_staging_folder_from_app_release():
    """Seed payloads should not be copied into the timestamped app code release."""

    script = _read_script("copy_release.ps1")

    assert '"_seed_shared"' in script


def test_remote_rollback_reapplies_required_environment_variables():
    """Rollbacks should restore the same environment contract as installs."""

    script = _read_script("remote_rollback.ps1")

    assert 'ChildPath "preview_assets"' in script
    assert 'ChildPath "draft_assets"' in script
    assert 'ChildPath "uploads"' in script
    assert "PREVIEW_ASSETS_ROOT = Join-Path -Path $sharedRoot -ChildPath \"preview_assets\"" in script
    assert "DRAFT_ASSETS_ROOT = Join-Path -Path $sharedRoot -ChildPath \"draft_assets\"" in script
    assert "UPLOAD_FOLDER = Join-Path -Path $sharedRoot -ChildPath \"uploads\"" in script
    assert 'APP_ENV = "production"' in script


def test_remote_rollback_starts_site_and_app_pool_after_switching_release():
    """Rollbacks should also leave IIS runtime components started."""

    script = _read_script("remote_rollback.ps1")

    assert "function Ensure-IisAppStarted" in script
    assert 'Start-WebItem $appPoolPath' in script
    assert 'Restart-WebItem $appPoolPath' in script
    assert 'Start-WebItem $sitePath' in script
    assert 'Restart-WebItem $sitePath' in script
    assert "Ensure-IisAppStarted -SiteName $siteName" in script


def test_manifest_declares_backup_retention_by_environment():
    manifest = json.loads((REPO_ROOT / 'deployment-manifest.json').read_text(encoding='utf-8'))

    assert manifest['backupRetentionDays']['development'] == 5
    assert manifest['backupRetentionDays']['production'] == 30


def test_backup_shared_creates_structured_zip_with_consistent_sqlite_copy():
    script = _read_script('backup_shared.ps1')

    assert 'Compress-Archive' in script
    assert 'source.backup(destination)' in script
    assert 'Copy-FolderContents -SourceRoot $assetsRoot' in script
    assert 'Copy-DataContents -SourceRoot $dataRoot' in script
    assert 'backupRetentionDays' in script


def test_register_backup_task_creates_environment_specific_daily_task():
    script = _read_script('register_backup_task.ps1')

    assert 'Register-ScheduledTask' in script
    assert 'DesignAtlas Shared Backup - ' in script
    assert 'New-ScheduledTaskTrigger -Daily -At' in script
    assert 'SYSTEM' in script
    assert 'current\\scripts\\backup_shared.ps1' in script


def test_remote_install_deploys_and_registers_backup_task():
    script = _read_script('remote_install.ps1')

    assert '[int]$BackupRetentionDays = 0' in script
    assert 'backupRetentionDays' in script
    assert 'Copying maintenance scripts into release' in script
    assert 'backup_shared.ps1' in script
    assert 'register_backup_task.ps1' in script
    assert 'db_admin.py' in script
    assert 'db_admin.ps1' in script
    assert 'sync_team_users.py' in script
    assert 'sync_team_users.ps1' in script
    assert 'Registering shared backup scheduled task' in script
    assert chr(39) + '-RetentionDays' + chr(39) + ', [string]$BackupRetentionDays' in script


def test_makefile_exposes_database_admin_targets():
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")

    assert "db-admin-dev:" in makefile
    assert "db_admin.ps1 -Environment development $(ARGS)" in makefile
    assert "db-admin-prod:" in makefile
    assert "db_admin.ps1 -Environment production $(ARGS)" in makefile


def test_makefile_exposes_team_user_sync_targets():
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")

    assert "sync-team-local:" in makefile
    assert "sync_team_users.ps1 -Environment local $(ARGS)" in makefile
    assert "sync-team-dev:" in makefile
    assert "sync_team_users.ps1 -Environment development $(ARGS)" in makefile
    assert "sync-team-prod:" in makefile
    assert "sync_team_users.ps1 -Environment production $(ARGS)" in makefile


def test_manifest_deploys_migrations_folder():
    manifest = json.loads((REPO_ROOT / "deployment-manifest.json").read_text(encoding="utf-8"))

    assert "migrations" in manifest["folders"]


def test_remote_install_stamps_and_upgrades_migrations_before_switching_current():
    script = _read_script("remote_install.ps1")

    assert "design-atlas_migration_$Timestamp.sqlite3" in script
    assert "HAS_ALEMBIC_VERSION=1" in script
    assert "db stamp 0001_initial_schema" in script
    assert "db upgrade" in script
    assert script.index("Running database migrations") < script.index("New-Junction -Path $currentPath -Target $releasePath")


def test_makefile_exposes_local_migration_targets():
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")

    assert "db-history-local:" in makefile
    assert "db-current-local:" in makefile
    assert "db-upgrade-local:" in makefile
    assert "db-migrate:" in makefile
    assert "flask --app app db upgrade" in makefile


def test_team_sync_wrapper_uses_server_paths_for_development_and_production():
    script = _read_script("sync_team_users.ps1")

    assert '[ValidateSet("local", "development", "production")]' in script
    assert 'Invoke-LocalSync' in script
    assert 'Invoke-ServerSync -SelectedEnvironment $Environment' in script
    assert 'current"' in script
    assert 'backend\\team.json' in script
    assert 'shared\\data' in script
    assert 'design-atlas.sqlite3' in script
    assert 'Copying local backend\team.json to remote temp file' not in script


def test_ffmpeg_preflight_precedes_migrations_and_release_switch():
    script = _read_script("remote_install.ps1")
    check = script.index("$ffmpeg = & $ensureFfmpeg")
    assert script.index('& (Join-Path $PSScriptRoot "stage_ffmpeg.ps1")') < check
    assert '$ffmpeg = & $ensureFfmpeg -ArchivePath (Join-Path $StagingPath "ffmpeg.zip")' in script
    assert check < script.index("$legacyItems =")
    assert check < script.index("Running database migrations")
    assert check < script.index("New-Junction -Path $currentPath -Target $releasePath")
    assert '"-FfmpegBinary", $ffmpeg.Executable' in script
    assert "'ensure_ffmpeg.ps1', 'ffmpeg-package.json'" in script


def test_ffmpeg_configuration_survives_iis_start_and_rollback():
    configurator = _read_script("flask_app_configurator.ps1")
    rollback = _read_script("remote_rollback.ps1")
    assert "FFMPEG_BINARY = $FfmpegBinary" in configurator
    assert "PATH = (Split-Path $FfmpegBinary -Parent)" in configurator
    assert "$environment['FFMPEG_BINARY'] = $state.FfmpegBinary" in rollback
    assert "$environment['PATH'] = (Split-Path $state.FfmpegBinary -Parent)" in rollback
