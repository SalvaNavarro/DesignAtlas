> [!WARNING]
> **NETWORK BACKUP BLOCKED - HISTORICAL SERVER ACCESS DENIED (checked 2026-10-13)**
>
> A previous deployment failed its network-share check while running as SYSTEM.
> Create, read, rename and delete checks could not proceed. Private deployment
> details have been removed; all server, domain and share names below are placeholders.
>
> **Required action for a new deployment:** configure a real destination and
> grant its server computer account list, create, read, rename and delete access
> at both share and filesystem levels. Repeat the check as SYSTEM.
> Workstation access does not prove server access.
>
> **Current backup scope:** The existing script creates local ZIPs containing
> only shared/assets and shared/data, using SQLite's backup API for .sqlite3
> databases. Production archives are stored on the same server in
> C:\inetpub\sites\design-atlas\shared\backups, with 30-day retention.
> The registered production task runs as SYSTEM; the registration script
> configures a daily midnight run in server local time. Development uses
> separate local backups with 5-day retention. Other application folders,
> including shared/uploads, shared/draft_assets, and shared/preview_assets,
> are outside this backup scope.
>
> **Network copying is not implemented or active.** The checksum checks,
> retries, 90-day network retention, and protection against deleting
> unmirrored local backups described below are planned behavior, not current
> safeguards. Current local retention deletes expired archives without
> checking for a network copy. This permission test did not verify a backup
> run or the integrity of existing backups.

# Production backup network copies

## Objective

Extend automated production backups to copy completed backup ZIPs to a
network folder, with checksum verification, automatic retries, and
independent retention.

This specification records the agreed design. Implementation has not
started.

## Existing implementation

Inspect these files before making changes:

- scripts/backup_shared.ps1
- scripts/register_backup_task.ps1
- scripts/remote_install.ps1
- deployment-manifest.json
- tests/scripts/test_deployment_scripts.py
- Makefile

The current backup script archives shared/assets and shared/data into
shared/backups. It uses SQLite's backup API for .sqlite3 databases.

Production local retention defaults to 30 days; development defaults to
5 days. The scheduled task runs daily at midnight in server local time,
as SYSTEM. Confirm these details against the current repository.

Preserve the existing archive contents and SQLite backup mechanism.
This work does not expand which application folders are backed up.

## Scope and destination

Enable network copying for production only. Preserve development's
existing local backup behavior.

Requested destination:

    O:\03_Projects\0888_Design_Atlas_Web_Backup\backup

Example share root (replace with your configured destination):

    \\files.example.invalid\backups

Use the UNC destination directly:

    \\files.example.invalid\backups\design-atlas

Keep the scheduled task running as SYSTEM. Do not depend on a user's
mapped drive or introduce stored service-account credentials.

Grant the server's domain computer account the necessary share and
filesystem permissions to create, read, rename, and delete destination
files. Determine the actual account during deployment; do not guess it.

Server connectivity and access under SYSTEM remain unverified.
Workstation access does not establish server access.

## Copy and retry behavior

1. Create the local production backup using the existing mechanism.
2. Scan existing completed local production archives on every run.
   The first run backfills all existing production archives; later runs
   copy new archives and retry missed copies.
3. Preserve archive filenames and the assets/data structure.
4. Discover only this application's production archives. Inspect
   historical naming, including any target-folder-based names, before
   defining the discovery rules.
5. Compute SHA-256 for each local archive.
6. If the final network archive already exists, compare its checksum.
   Existence alone does not establish successful copying.
7. Otherwise, copy to a temporary filename in the destination directory.
8. Verify the temporary file's SHA-256 against the local archive.
9. Publish the final ZIP name only after successful verification, using
   a rename within the destination directory.
10. Repair mismatched existing network archives through the same
    verified publication process.

Temporary network files must not look like completed backup ZIPs.
Interrupted copies must remain ineligible for archive discovery and
retention cleanup. Clean up files owned by the current attempt where
possible.

Also ensure failed local ZIP creation cannot leave a partial archive
that a later backlog scan treats as complete.

Retain scheduled overlap protection. Network operations must be bounded
and compatible with the existing scheduled execution limit.

## Independent retention

- Keep production local retention at 30 days by default.
- Set network retention to 90 days by default.
- Configure these retention periods independently.
- Calculate network archive age from its original filename timestamp,
  not copy time or filesystem modification time.
- Run network cleanup only after copying and verification succeed for
  the eligible backlog.
- Delete only recognized production backup archives owned by this
  application. Preserve unrelated and unrecognized files.
- Never delete an expired local production archive until its network
  copy has been checksum-verified.
- If network verification is unavailable or fails, preserve the local
  archive beyond its normal retention period.
- Backfill and retry include archives older than 90 days. Once verified,
  ordinary retention may remove them from both locations.

Implement ordering explicitly:

    create local backup
    copy and verify backlog
    perform permitted retention cleanup

Maintain verification evidence for local deletion during that run,
including when network cleanup removes an archive older than 90 days.

A prolonged outage can increase local disk usage because unmirrored
archives remain on the server. Document this operational consequence.

## Failures and visibility

A network failure must preserve completed local backups.

Write persistent timestamped logs on the server, preferably under
shared/logs. Identify the archive, operation, and failure reason.
Distinguish local backup completion from network-copy completion.

Return a nonzero process exit code on copying, verification, or required
cleanup failure, so Task Scheduler reports a failed result.

Do not report overall success while required copies remain unverified.
Skip unsafe cleanup after network failure. Retry missed or mismatched
copies automatically on the next daily run.

No email, messaging, or active notification integration is required.
Do not log credentials or secrets.

## Configuration and integration

Follow existing manifest and script-parameter conventions. Add clearly
named production destination and network-retention settings. Validate
retention periods as positive integers.

Trace settings through deployment, the deployed manifest, scheduled-task
registration, and manual invocation. Verify whether the manifest is
actually packaged into releases; do not assume it is available.

Inspect all backup-script callers, including production database
administration and team-user synchronization. Production copying must
work through existing entry points, including callers that may not
explicitly pass an environment.

Resolve production configuration safely without enabling copying for
development or ambiguous custom targets.

## Acceptance tests

Use disposable local folders to simulate the network destination.
Add behavioral tests following repository conventions; source-text
assertions alone are insufficient.

Verify:

1. Production creates a usable local ZIP and a checksum-identical
   network ZIP with the expected assets/data structure.
2. Development does not access the network destination and retains
   existing local behavior.
3. Existing production archives are backfilled. Verified matching
   network archives do not require recopying.
4. An unavailable or unwritable destination logs failure, returns
   nonzero, and preserves completed and expired unmirrored local ZIPs.
5. A subsequent successful run copies the backlog and permits local
   cleanup after verification.
6. Checksum failure never publishes a completed network ZIP or permits
   deletion of the unverified local source.
7. An existing corrupted network ZIP is detected and repaired.
8. Interrupted local and network copies are not mistaken for completed
   backups on a subsequent run.
9. Retention periods operate independently, with network age determined
   by filename even when filesystem modification times are newer.
10. Network cleanup is skipped after copy/verification failure.
    Unrelated, development, and unrecognized files are preserved.
11. Archives older than both retention periods are verified before local
    deletion becomes eligible.
12. Deployment and scheduled-task configuration reach the backup script,
    and copying failure propagates to the process exit code.

Inspect generated ZIP contents and run relevant automated checks.
Report checks that cannot run.

## Deployment and completion

Document deployment of updated scripts/configuration, required share
and filesystem permissions, and verification under the actual scheduled
task identity.

After deployment, verify:

- A completed local archive.
- The matching network archive and SHA-256 checksum.
- Persistent log entries.
- The Task Scheduler result.
- Daily scheduling and retry behavior.

Implementation is complete when code, tests, and operational instructions
satisfy this specification.

Do not claim copying is active until server access and an actual
scheduled run have been verified. Distinguish implementation verification
from deployment verification.
