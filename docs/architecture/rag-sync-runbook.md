# Production-owned RAG indexing and development copies

The production server database is the sole source for the shared Azure AI Search index (ADR 0005). Every non-deleted, RAG-enabled production task is eligible. Production searches the shared index; local development and the development server restrict Azure retrieval to the imported RAG Tester identity. Keyword Retrieval searches all non-deleted Production Tasks in the current environment, including tasks not enabled for Azure indexing. It does not require a tester import, but pauses while an import or recovery lock is present.

`RAG_ENVIRONMENT` is distinct from `APP_ENV`: IIS uses production Flask hosting on both sites. Deployment sets the RAG environment explicitly, and sets `RAG_INDEX_WRITER_ENABLED=false` for the web process. The production worker alone uses `RAG_ENVIRONMENT=production`, `RAG_INDEX_WRITER_ENABLED=true`, and a Search write key. All web processes, including local/dev, must use query-only Search keys. The application guard supplements credential separation; it cannot revoke an existing Azure admin key held elsewhere.

## Nightly indexing

Publication through drafts and `/api/tasks`, edits (including changing `enable_rag`), and soft deletion record durable refresh markers in their database transaction. Draft saves/previews do not. Web requests never call Azure indexing.

The nightly scheduled task invokes `scripts/run_rag_worker.ps1`, which runs `scripts/rag_sync.py --once`. Only pending tasks are processed. An idle run makes no Azure calls. Changed tasks replace their chunks; disabling RAG or soft-deleting removes their indexed chunks. Failed updates remain pending for the next run. Changes may therefore take until the next night to appear in Search.

**Increasing indexing frequency requires the user's explicit approval.** This constraint is also recorded beside the schedule and worker entry point. There is no continuous polling and no automatic full reconciliation. Indexing splits text locally and uploads ordinary Search documents; it does not invoke embeddings or answer generation. Existing Free-tier, preflight, and storage guards remain in force.

### Worker setup

Deployment stages the manifest folders, but the final release excludes `scripts` and then copies an explicit runtime list in `scripts/remote_install.ps1`. That list includes `run_rag_worker.ps1`, `rag_sync.py`, and `rag_ingest.py`. The `register-rag-prod` and tester-copy wrappers run from the workstation.

Deploy the new code and complete the production cutover below before enabling the nightly task. On the production server, create `shared/config/rag-worker.json` under the production app root with this structure (never commit its actual values):

```json
{
  "RAG_ENVIRONMENT": "production",
  "RAG_INDEX_WRITER_ENABLED": "true",
  "AZURE_SEARCH_ENDPOINT": "https://YOUR-SERVICE.search.windows.net",
  "AZURE_SEARCH_INDEX": "YOUR-INDEX",
  "AZURE_SEARCH_API_KEY": "WORKER-ONLY-WRITE-KEY",
  "AZURE_ALLOWED_GEOGRAPHY": "uksouth"
}
```

Restrict the directory/file ACL to Administrators and SYSTEM; remove inherited access for IIS identities and other users. Do not put this key in web.config, app-pool variables, source control, command arguments, or logs. The task runs as SYSTEM. Its runner explicitly sets the database to `shared/data/design-atlas.sqlite3`, assets to `shared/assets`, and logs to `shared/logs`; it does not inherit IIS configuration. Confirm these are the actual production paths before cutover. The runner uses the existing public-network Free Search profile and requires the verified receipt at `shared/logs/azure_resources/preflight.json`.

From the workstation:

```powershell
make register-rag-prod
# Optional nightly time in server local time (default 02:00):
make register-rag-prod ARGS="-At 03:00"
```

Registration does not execute indexing. Windows Task Scheduler starts the task daily, runs a missed start when available, and prevents overlapping instances. Inspect `DesignAtlas RAG Index - production` last-run status and `shared/logs/app.log` for failures. A run has a two-hour execution limit. A forcibly interrupted run can leave a writer lock; confirm no worker is active before clearing it.

### Initial cutover and exceptional reconciliation

Verify the actual production database, index, eligible content, and Free preflight evidence. Stop existing writers and remove write credentials from local/dev and all web processes. Make a production backup using the existing backup workflow. If the index does not exist, initialize it with the guarded rebuild procedure under the production writer configuration.

On the production server, run the deployed runner once with `-Reconcile`:

```powershell
& C:\inetpub\sites\design-atlas\current\scripts\run_rag_worker.ps1 -Reconcile
```

This indexes eligible production tasks and removes documents that no longer belong to production, including previous local-only content. Reconciliation is destructive to orphaned index documents; verify the database/index pair first. Register the nightly task after verifying results. Later, reconcile explicitly after a database restore, hard deletion, or direct database edits that bypass refresh markers. Do not add `-Reconcile` to the nightly schedule.

## Copying RAG Tester

Create RAG Tester as a published, RAG-enabled task under a dedicated new project on production. Copy `devtools/rag-tester.example.json` to the ignored `devtools/rag-tester.local.json` and set the assigned `projectId` (string) and `taskNo` (integer, including zero). Names are not selectors. The existing sample seed script does not preserve production identity and is not used for replication.

```powershell
make sync-rag-tester-local
make sync-rag-tester-dev
```

The commands use PowerShell remoting to `YOUR_SERVER` and production/development folder names from `deployment-manifest.json`. Optional `-ComputerName`, `-SitesRoot`, `-ConfigPath`, and `-Credential` parameters are available on `scripts/sync_rag_tester.ps1`. Run from a workstation identity authorized for remoting and the relevant files. A standalone stdlib utility from `devtools` is staged temporarily on the server, so devtools does not need to be deployed with the website. The source database is opened read-only; the export writes only a temporary bundle. Server database/media paths follow the existing shared-directory convention. Local paths come from `backend.config.Config`.

The bundle includes the project, selected task, blocks, text, images/videos, associated category/visibility/user records and user-task links, and the task media directory including `thumbnail.webp`. Team portrait files are not copied; use the existing team setup for those. IDs, names, content ordinals, and filenames are preserved. Source and destination migration revisions must match. If the source is missing, deleted, disabled, or missing referenced media, export stops and the destination is unchanged.

Imports require a dedicated destination project. The first import refuses any existing project with that ID. Later imports overwrite only the previously imported tester and refuse additional tasks in its project, active destination drafts, conflicting lookup/user identities, and unrelated media-path collisions. Resolve collisions explicitly; the tool never reallocates citation IDs or overwrites unrelated records. It neither copies drafts/refresh markers nor enqueues Azure writes.

Successful import writes `shared/logs/rag-tester.json` (or local `RAG_TESTER_STATE_PATH`) with the imported identity. Both retrieval paths read this state each time, so refreshing it needs no app restart. An absent/invalid state fails closed in local/dev; production ignores it. Deploy the retrieval changes before using the copied task. Local/dev Search credentials must remain query-only even if the copied task has `enable_rag=true`.

Refresh after production edits; local changes to the imported task/media are disposable. Production indexing remains nightly, so wait for that run before expecting matching Azure results. Stale citations whose text differs from local content are excluded by existing generated-answer evidence validation.

### Copy recovery

Each import saves a database snapshot and prior state/media under `shared/logs/rag-tester-backups/<UTC timestamp>`. Ordinary failures roll back database changes and restore media/state. Keep these snapshots until the copy has been verified; remove old snapshots deliberately to manage disk use. Copying and browsing need not coordinate, but avoid editing the source or destination task during the command.

Database commit, media replacement, and state publication are not a single cross-filesystem transaction. A process/machine crash can leave partial filesystem changes and a `rag-tester.lock`. Stop the destination app and confirm the importer is no longer running. Recover the database, prior state and task media from the matching snapshot before removing the lock and retrying; account for other destination edits made since that snapshot. Do not blindly restore a whole database over unrelated newer work. Azure retrieval also refuses to run while that import lock exists.

## Synchronization consistency

Uploads replace documents by stable chunk ID. Obsolete IDs are deleted within the affected task. The worker validates operation acknowledgments and waits for expected content to become searchable before acknowledging a marker. A concurrent newer publication changes the timestamp, so an older pass cannot clear it. Failures log sanitized exception types and retain pending work.

All production index writers share `LOG_ROOT` and the existing `azure_resources/rebuild.lock`. Never run independent databases against the same index. Search preflight has no time-based expiry; repeat verification when resources, configuration or operator approval change.

## Verification

`tests/backend/test_rag_environment.py` covers copy identity, replacement, collision refusal, rollback, development retrieval scope, production write guards, and idle runs. Existing `test_rag_sync.py` covers publication, edits, disabling, deletion and retries. Tests use isolated SQLite databases and fake Azure clients; no live Azure writes are needed.
