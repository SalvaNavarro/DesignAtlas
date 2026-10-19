# Azure text-search demonstration runbook

The shared index is now production-owned. Follow [production setup and development copies](rag-sync-runbook.md) for environment ownership, nightly indexing, and initial cutover. Any rebuild/upload below must run against the production database with `RAG_ENVIRONMENT=production` and `RAG_INDEX_WRITER_ENABLED=true`; local/dev processes must never upload to the shared index.

For the optional credit-funded natural-language answer extension, follow the [generation runbook](rag-generation-runbook.md). Its separate verified profile permits bounded model usage; the steps below configure the Free Search-only baseline.

The application stays usable through Keyword Search while Azure is off. No Blob Storage, model deployment, or new application hosting is needed. The global Azure switch does not remove the index or its data.

## One-time Microsoft setup

1. Sign in to [Visual Studio subscriptions](https://my.visualstudio.com) with the account holding the eligible benefit. Activate the Azure benefit if needed; verify the resulting subscription is the VS credit subscription. An IDE licence alone is not proof of eligibility.
2. In [Azure Portal](https://portal.azure.com), create or select an Azure AI Search **Free** resource in the approved region under that subscription. Use the designated production-owned shared index. If Free capacity is unavailable, stop; do not select a paid tier or remove the spending limit.
3. Record the Search endpoint, region identifier (for example `uksouth` only if approved), resource ID, and index name. Under Search **Settings > Keys**, obtain a query key for Flask and an admin key for the operator's separate process. API keys authorize Search access, not subscription billing checks.
4. Verify the subscription spending limit, sample-data approval, no billable dependencies/diagnostics/transfer additions, and key separation. The application cannot certify uninspected billing settings. See [benefit activation](https://learn.microsoft.com/en-us/azure/devtest/offer/quickstart-individual-credit), [Search creation](https://learn.microsoft.com/en-us/azure/search/search-create-service-portal), and [API keys](https://learn.microsoft.com/en-us/azure/search/search-security-api-keys).

## Local and server configuration

Copy `.env.example` to the gitignored root `.env` locally. Fill in the endpoint, index, approved region, and **query key only**. The loader supports an optional file; it does not create it. Existing process environment values take precedence. Leave Azure disabled initially. On the server, supply equivalent settings to the Flask/IIS process; do not place an admin key in its environment or shared `.env`.

Keep the usual database and media configuration. Only approved non-deleted Production Tasks with `enable_rag=true` are sent to Azure. Production Keyword Search covers all non-deleted Production Tasks; local/dev retrieval is limited to the imported RAG Tester. The flag is on Tasks, not Projects.

Run Python commands below with `uv run python` (or the existing `.venv/Scripts/python.exe`). Keep credentials out of shell history, command-line arguments, saved transcripts, and logs. In a **separate operator process**, supply the admin key as its process-level `AZURE_SEARCH_API_KEY`, overriding the query key in `.env`. Supply `RAG_AZURE_ENABLED=true` there when performing approved operations. Use the same `LOG_ROOT` as Flask so the runtime can read the verification receipt.

## Preflight, manual rebuild, and demonstration

1. Prepare documents locally without contacting Azure:
   ```text
   uv run python scripts/rag_ingest.py
   ```
2. Copy `scripts/rag_preflight.example.json` to `shared/logs/azure_resources/operator-checklist.json` (create the directory if needed). Fill in the resource ID, exact index, and current UTC ISO timestamp including timezone. Set each boolean to true only after verification. `no_billable_dependencies` covers the whole end-to-end profile including marketplace, diagnostics, data-transfer, and model connections. False or missing confirmations and invalid timestamps block preflight.
3. Sign in to Azure CLI as the operator using `az login`. This is only for read-only resource inspection; the app itself uses Search API keys. The command inspects the exact resource ID from the checklist, not whichever subscription happens to be the CLI default. Then run in the admin-key process:
   ```text
   uv run python scripts/rag_ingest.py --preflight-checklist shared/logs/azure_resources/operator-checklist.json
   ```
   The executable checks Free SKU, region, provisioning readiness, available index/storage capacity, and absence of indexers, skillsets, vector/semantic index configuration, and paid semantic billing. It makes no changes to resources. Azure API failures remain unknown and block verification.
4. Preflight writes `preflight.json` under `LOG_ROOT/azure_resources`, bound to endpoint, index, and region with no time-based expiry. Verification and confirmation timestamps are retained for audit. It is local operator evidence, not a security token or absolute cost guarantee. Restrict file writes to trusted operators; grant the Flask identity read access to the receipt and appropriate access for rotating operational logs. A failed recheck revokes the old receipt. Repeat checks after resource, configuration, or operator approval changes; daily renewal is not required. The runtime checks this file without needing admin credentials or Azure management access.
5. Pause queries and content editing. In the admin-key process:
   ```text
   uv run python scripts/rag_ingest.py --upload-azure --maintenance-confirmed
   ```
   This is destructive only to the designated index contents. It checks every deletion/upload acknowledgment and waits for searchable IDs to match the prepared document set. Failures exit nonzero, keep Azure query readiness blocked in `index_state.json`, and require operator correction then a complete rerun. Do not resume the demonstration merely because keyword fallback works. The lock prevents concurrent rebuild commands; after a process crash, confirm no operator rebuild is still running before manually removing `rebuild.lock` and rerunning. No automatic resource upgrades occur.
6. After successful verification, explicitly set `RAG_AZURE_ENABLED=true` in Flask's **query-key** environment and restart Flask (or recycle its IIS process). A separate operator's environment does not enable the app. Keep existing refresh markers as indications to check content freshness; this prototype does not automatically consume/clear them. Rebuild manually after publication changes.
7. Evaluate a small agreed set of real sample questions against expected relevant tasks. Verify Azure AI labels first, then additional Keyword Search tasks, including distinct tasks within the same project and duplicate tasks matched by both engines. Each engine returns up to eight citations; the cards are deduplicated by project/task. Check empty results, outages, keyword-supplement failure, and failed rebuild behavior using the offline tests. Never disable production networking just to simulate an outage.

Resource status is written as rotating UTF-8 text/JSON-line records in `shared/logs/azure_resources/resources.log` (5 MiB, five backups). Logs distinguish observed, verified, failed, unknown, and disabled states and omit content/credentials. Management observations happen during operator preflight; there is no background Azure polling. Changing logging location also changes the receipt location; recheck or deploy the matching verified evidence there.

## Optional live smoke test

After preflight and successful rebuild, use a **query-key** process with the same `LOG_ROOT`, and explicitly set `RAG_RUN_AZURE_SMOKE=true`, `RAG_AZURE_ENABLED=true`, `AZURE_SEARCH_SMOKE_QUERY`, and `AZURE_SEARCH_SMOKE_CHUNK_ID` for a known approved indexed sample. Run:

```text
uv run python -m pytest tests/backend/test_rag_azure_smoke.py -q
```

The smoke test makes read-only queries against the existing index through `/api/rag`; it checks Azure provenance and Project Rollup. It cannot pass solely through keyword fallback, creates no disposable index, and is skipped in ordinary test runs. It is not a substitute for the question-set relevance evaluation or billing checks.

## End the demonstration

Set `RAG_AZURE_ENABLED=false` in Flask's environment and restart/recycle the process. Stop existing operator jobs and remove/disable their Azure-enabled process settings too. Changing a file does not cancel in-flight work or update other processes. Subsequent queries use Keyword Search; uploads, live tests, and resource network checks are blocked. Task selections and indexed Azure data are preserved. Deleting indexed data, if desired, is a separate explicit operation. No automatic enabling occurs on restart; the absent switch defaults to false.

For the existing server prototype, repeat resource/config verification and transfer only the matching verified receipt to its persistent `LOG_ROOT`, retaining query/admin separation. Do not provision new hosting. Keep the server off until the workstation demonstration and server configuration checks pass.
