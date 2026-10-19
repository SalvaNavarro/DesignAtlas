# RAG Prototype Specification

Environment ownership follows [ADR 0005](../docs/adr/0005-use-production-as-shared-rag-index-source.md): production alone writes the shared index, nightly pending-only indexing is automatic, and local/dev query only the imported RAG Tester. See the [sync runbook](../docs/architecture/rag-sync-runbook.md). Increasing the nightly frequency requires explicit user approval.

Updated: 2026-10-05. This specification separates implemented behavior from the intended first-prototype configuration. The implementation now supplies the application behavior described below; actual Azure resources, credentials, billing, and live relevance still require the operator setup and demonstration checks.

## Optional credit-funded generation extension

The working Free Search demo is extended by the agreements recorded in the [generation runbook](../docs/architecture/rag-generation-runbook.md). This section supersedes the earlier milestone's blanket ban on cloud answer generation **only when the independent generation profile is explicitly enabled and verified**. Search remains Free and text-only. Embeddings, Blob Storage, fine-tuning, paid Search tiers, agents, new hosting and conversational history remain out of scope.

- `RAG_GENERATION_ENABLED=false` by default. Both it and the master `RAG_AZURE_ENABLED` must be true for a model call. Generation failures preserve current retrieval/cards and return deterministic excerpts with separate generation metadata.
- A small economical Azure OpenAI model on **regional Standard** deployment must match the approved geography. Initial supported model/version pairs are `gpt-4.1-mini`/`2025-04-14` and `gpt-4o-mini`/`2024-07-18`; availability, quota and price are verified operationally, never assumed.
- Credit-funded usage is now allowed within the VS subscription's **$50 total allowance**. The subscription spending limit must stay On and separately billed services are excluded. An additional shared **$5 generation allowance per actual subscription billing period** uses one server-owned persistent ledger, atomic reservations and no automatic refunds, retries or reset. Workstations reserve over the existing server's authenticated HTTPS endpoint; authority/accounting failure blocks generation. This application cannot account for unrelated Azure usage; the subscription spending limit is essential.
- Only retrieved passages matching current nondeleted SQL Tasks with `enable_rag=true` enter the prompt, together with the question. Removed approvals and changed/stale passages are excluded. Keyword-only content remains local unless independently approved. This is a demo cloud-processing opt-in, not an ACL or change to ADR-0002.
- One model request, at most 512 output tokens, within a **10-second generation-stage deadline**. A killable worker bounds network/process time. Timeout retains the maximum-cost reservation because Azure may already have processed the request. SQL evidence loading shares the remaining deadline; timed-out read-only work cannot initiate model calls and is limited to one outstanding read per process.
- Answers normally contain 1?3 short paragraphs with validated clickable numbered citations, no outside knowledge, and explicit insufficiency/conflict handling. Labels distinguish **AI-generated answer** from **Retrieved excerpts**, independently of retrieval labels. No approved evidence means no model call.
- Acceptance includes the runbook's 15-question live evaluation and offline tests for approval changes, citation validation, timeout, accounting concurrency/exhaustion, authority outage, and both switches. Offline tests do not certify live answer quality or billing. Actual Azure setup and evaluation remain operator work.

| Generation module | Responsibility |
| --- | --- |
| `generators.py` | Select current approved evidence, build a bounded grounded prompt, validate model response/citations, return generated text or excerpts and generation metadata |
| `generation_policy.py`; `scripts/rag_generation.py` | Verify subscription spending-limit state and regional small-model deployment plus dated operator attestations; publish expiring generation evidence independently of Search |
| `generation_budget.py`; `budget_api.py` | Single persistent $5 authority ledger; serialize reservations before calls; serve authenticated reservation requests from workstation/server processes |
| `generation_transport.py` | One Azure REST request in a subprocess with a remaining wall-clock timeout; no retries or redirects; API keys stay in backend process pipes |
| `RagAnswerText.tsx` | Render generation status, fallback explanation and safe numbered task links; keep the existing retrieval cards unchanged |

For Azure versus Ollama/Chroma, the optional extension now adds Azure-hosted natural-language synthesis to the existing Azure text index. Ollama would instead perform model inference on local hardware and Chroma would provide local vector retrieval; neither is implemented here. The comparison and constraints below describe the original retrieval-only milestone unless explicitly superseded above.

## Intent

**Azure AI Search is the primary engine when Azure operations are enabled. Show Azure results first, followed by additional Keyword Retrieval matches.** Keep keyword search available when Azure is off or technically unavailable. Preserve answers, citations, and ordered project IDs, with visible source labels.

The first prototype must use only the eligible Visual Studio Professional dev/test subscription and a non-billable Azure footprint. Spending monthly credit on paid services still incurs usage charges. To meet the stricter no-additional-cost requirement, use Azure AI Search **Free**, ordinary text retrieval, existing application/database infrastructure, and the current deterministic answer generator. No paid search tier, cloud model, new hosting, or storage resource is required or permitted for this milestone.

Azure AI Search retrieves content; it is not an answer-generating LLM. The first milestone proves indexing, retrieval, fallback, citations, and Project Rollup. It does not promise vector search or LLM synthesis. Ollama and Chroma are a comparison architecture, not the fallback to implement.

## Current architecture and decisions

- SQLAlchemy's **Migrated Content Model** (`Project`, `Task`, `Block`, `Text`, `Image`, `Video`) is authoritative. The historical project-summary/Chroma/Ollama description in `migration/description_rag.md` is not the current implementation. Follow [ADR-0001](../docs/adr/0001-use-migrated-content-model-for-rag.md).
- Azure indexing uses non-deleted Production Tasks with `enable_rag=true`. Keyword Retrieval searches all non-deleted Production Tasks, irrespective of `enable_rag`. Drafts and Preview content are outside both paths.
- Existing image and video captions are indexed as text. No caption generation, OCR, media upload, or image embeddings are needed.
- `/api/rag` returns `answer`, `citations`, `project_ids`, and `retrieval` metadata.
- `RAG_BACKEND=local` selects `LocalRagRetriever`, the deterministic Keyword Retrieval implementation. It does not select Chroma or Ollama.
- Code defaults to `RAG_BACKEND=azure_search`, `RAG_SEARCH_FALLBACK_MODE=keyword_on_unavailable`, and `RAG_AZURE_ENABLED=false`. Keyword Search therefore works by default; Azure becomes primary only after explicit enablement and successful preflight.
- [ADR-0002](../docs/adr/0002-temporarily-ignore-rag-confidentiality.md) intentionally defers confidentiality enforcement. Neither `enable_rag` nor the accepted `user_context` parameter is an access-control mechanism. This specification preserves that decision and does not claim confidential content is filtered.

See the [implementation walkthrough](../docs/architecture/rag-walkthrough.md) and [Keyword Retrieval Fallback specification](rag_keyword_retrieval_fallback.md) for context. Current source files establish implemented behavior. The mixed-result and Azure-switch decisions below supersede the earlier fallback-only target in the linked specification; they are implemented by the orchestration and frontend changes described here. Older requirements for mandatory cloud generation or private networking do not apply to this Free-tier sample-data milestone.

## Main modules

Keep the existing small interfaces. Both retrievers return ranked citations so HTTP handling, answer assembly, and Project Rollup remain independent of the retrieval backend. Paths without a prefix below are under `backend/services/rag/`. These are application modules, not separately hosted Azure resources.

| Module and location | Interface and responsibility | Limits and invariants |
| --- | --- | --- |
| Request handling: `backend/api.py`; frontend `frontend/src/api/rag.ts` | Validate a non-empty `message`, call `answer_question()`, and expose the common response to the browser. Home Chat uses this API; the standalone `/rag` page and compatibility endpoint have been removed. | Invalid input returns 400. Azure credentials and SDK calls stay on the backend. |
| Orchestration: `service.py` | `answer_question()` checks Azure enablement, combines retrieval results with source provenance, handles outages, and invokes answer generation. Dependencies are injectable for tests. | Combine Azure matches first and additional keyword tasks second; use keyword alone when Azure is off or unavailable. Preserve ranking within each engine; never compare engine scores. |
| Content extraction: `chunking.py` | `build_rag_chunks()` creates Azure-eligible Content Chunks; `build_keyword_retrieval_chunks()` creates the broader keyword corpus. Normalize task/project metadata, text, and existing captions. | Preserve stable IDs, source identity, and the different task eligibility rules. SQL remains authoritative. |
| Contracts and projection: `types.py`, `projection.py` | Define chunks, citations, answers, retrieval metadata, index fields, and conversions; extend results with per-result engine provenance for mixed responses. `ordered_project_ids()` deduplicates by first citation occurrence. | Project IDs remain strings, including leading zeros. Scores are backend-specific, not confidence probabilities. |
| Retrieval: `retrievers.py` | `RagRetriever.search(question, user_context=...)` returns ranked citations. `AzureSearchRagRetriever` queries Azure; `LocalRagRetriever` scores SQL-derived chunks using keyword matches. | Free profile sends text queries only. Keyword Retrieval needs no model, vector store, or Azure credentials. |
| Azure access: `azure_clients.py` | Construct query/index SDK clients and validate endpoint, index, geography, authentication, and logging settings. | Config validation does not prove resource SKU, billing, RBAC, region, or network isolation. |
| Ingestion: `ingestion.py`, `scripts/rag_ingest.py` | Build schema/documents and explicitly rebuild the designated development index: remove old documents, upload replacements in batches, and report failures. | No resource provisioning or automatic upgrade. Rebuild is destructive and non-atomic; partial results can exist during failures. |
| Answer assembly: `generators.py` | `RagAnswerGenerator.generate()` separates answers from retrieval. Retain `SimpleRagAnswerGenerator`: assemble up to three unique snippets or an insufficient-material response. | No LLM inference or token charges. Do not describe snippet assembly as model synthesis. |
| Publication freshness: `refresh_markers.py` | `mark_rag_refresh_needed(project_id, task_no)` records that changed Production Task content needs indexing. | A marker does not run ingestion. Azure may stay stale until explicit rebuild; keyword retrieval reads current SQL content. |
| Configuration and cost checks: `backend/config.py` and operator preflight | Apply the Azure-only switch at every Azure entry point, verify the permitted resource profile, and log resource status before ingestion or live tests. | Config loading exists; the Azure-only switch, resource-status logs, automated resource checks, and operator-checklist gate are implemented; actual resource verification remains operational work. |

## End-to-end flows

```mermaid
flowchart TD
    SQL[(Migrated Content Model)] --> CH[Content extraction]
    CH --> ING[Explicit ingestion: enable_rag tasks]
    ING --> AZ[(Azure AI Search Free text index)]
    Q[POST /api/rag] --> O[Validation and orchestration]
    O -->|Azure enabled| R[Azure retriever: primary]
    R --> AZ
    R --> C[Azure-first results with source metadata]
    O --> K[Keyword Retrieval: supplement or standalone]
    SQL --> K
    K --> C
    C --> A[Deterministic snippet answer and Project Rollup]
    A --> OUT[Answer, citations, project_ids, retrieval metadata]
```

### Content and ingestion

Use one dedicated development index, normally `atlas-project-rag`, with one document per Content Chunk. Keep the current schema:

| Fields | Type and purpose |
| --- | --- |
| `id` | String key; stable chunk identity. |
| `project_id`, `task_no` | String and integer; filterable source identity. |
| `project_name`, `task_name` | Searchable/filterable strings. |
| `category_id`, `content_type` | Filterable metadata; content types include `metadata`, `text`, `image_caption`, `video_caption`. |
| `chunk_text` | Searchable text for retrieval and snippets. |
| `source_uri`, `asset_uri` | Retrievable task/media references; assets stay on existing storage. |
| `updated_at` | Filterable/sortable date/time for freshness diagnostics. |

Retain approximately 800-character chunks with 80-character overlap and the current identity format:

```text
{project}_{task}_{block}_{content_type}_{source_ordinal}_{chunk_index:04d}
0888_0_1_text_0_0000
```

Task source links use `/tasks/{project_id}/{task_no}`. Rebuilding unchanged content preserves IDs. Full rebuilds remove stale documents, including tasks deleted or removed from Azure participation. Treat any upload failure as an unsuccessful refresh; counts alone do not demonstrate success. Pause demonstration queries and content editing during each manual rebuild. Check individual deletion/upload results and return an unsuccessful exit status on partial failure. Verify index readiness before resuming; recover by rerunning the full rebuild. No staging index or atomic index switching is required initially. Keyword results must not conceal incomplete Azure ingestion. Published changes become searchable in Azure after the next successful manual rebuild.

For this profile, omit `content_vector`, vectorizers, skillsets, indexers, and semantic query options. Push text documents directly from the existing application. The Free prototype rejects model settings and uses text-only schema/query construction. Vectorization and complete ingestion-time embeddings are separate future work.

### Query, ordering, and fallback policy

1. Reject invalid input before retrieval.
2. Check Azure enablement before constructing clients or making network calls. When off, run Keyword Retrieval directly; this is intentional keyword-only operation, not an Azure failure.
3. When Azure is enabled and selected, retrieve Azure text-search matches and keyword matches. Display Azure Task cards first, followed by additional keyword tasks. Preserve each engine's ranking. Retain the existing Task cards and deduplicate by `(project_id, task_no)`, with Azure taking precedence for the same task returned by both engines. Distinct tasks from the same project remain visible; ordered `project_ids` are deduplicated separately for compatibility. Never compare engine scores.
4. With `RAG_SEARCH_FALLBACK_MODE=keyword_on_unavailable`, technical Azure unavailability gives keyword-only results. Recognized failures include client/configuration unavailability, connection/timeouts, SDK authentication failures, HTTP 429, and server errors. Unrelated programming errors, invalid queries, and generation failures must not be treated as retrieval outages.
5. A successful empty Azure result is not an outage: keyword matches may still appear as normal supplementation without a fallback claim. If both successful searches are empty, return the insufficient-material answer.
6. If outage fallback is disabled or both retrieval paths are unavailable, return a clear unavailable error (503 for `RagBackendUnavailable`). Do not provision resources or switch cloud providers.
7. Assemble the deterministic answer from the ordered citations and deduplicate project IDs in citation order. Retrieve up to `RAG_TOP_K=8` citations per engine: at most sixteen before deduplication, not sixteen guaranteed Task cards. Do not issue extra queries to refill the list after deduplication. Each citation carries `source=azure_search|keyword`. Retrieval metadata includes `backend`, `fallback`, `reason`, `status=complete|partial`, `azure=success|disabled|not_selected|unavailable`, and `keyword=success|unavailable`. A successful supplemented request uses `backend=mixed`, including an empty Azure result; metadata describes engines attempted, not just engines with matches.

If Azure succeeds but Keyword Retrieval fails, retain the Azure results, mark keyword supplementation unavailable in response metadata, and log the failure. A successful empty Azure result with failed supplementation must not be presented as a complete search of both sources. If Azure is off/unavailable and keyword search also fails, return the unavailable response.

Keyword Retrieval deliberately searches broader Production Task scope than Azure. It is not authorization. Display the exact labels **Azure AI** and **Keyword Search** on their corresponding Task cards and citation entries. An Azure-sourced Task card wins deduplication and carries the Azure AI label; separately displayed citations retain their actual source. The Azure AI label identifies retrieval provenance, not LLM synthesis.

A single response-level backend value cannot label mixed results correctly. Extend the response and frontend contracts with per-result provenance while preserving existing answer, citation, and ordered project-ID fields. Retain `frontend/src/pages/RagPage.tsx` Task cards and their project/task identity. Project Rollup must not collapse distinct tasks from the same project. Citation identity must also handle chunks returned by both engines without duplicate frontend keys. The response/frontend contract now supports these labels; absent provenance on an older response is not guessed.

Example response with successful Azure and keyword searches, where only Azure returned a distinct citation:

```json
{
  "answer": "Design Atlas / Habitat: ...",
  "citations": [{
    "project_id": "0888",
    "task_no": 0,
    "project_name": "Design Atlas",
    "task_name": "Habitat",
    "chunk_id": "0888_0_1_text_0_0000",
    "content_type": "text",
    "snippet": "...",
    "source_uri": "/tasks/0888/0",
    "score": 2.1,
    "source": "azure_search"
  }],
  "project_ids": ["0888"],
  "retrieval": {"backend": "mixed", "fallback": false, "reason": null, "status": "complete", "azure": "success", "keyword": "success"}
}
```

Current outage fallback metadata is `{"backend":"keyword","fallback":true,"reason":"azure_unavailable"}`. Explicit `RAG_BACKEND=local` remains available for offline development/tests; current direct-local metadata uses `backend=local`, not `keyword`. Both direct keyword operation and outage fallback display Keyword Search labels. Intentional Azure-off operation and successful keyword supplementation must not be reported as Azure outages.

## Resources and zero-additional-cost constraints

Microsoft documentation checked on 2026-10-05 lists a $50 monthly dev/test credit for eligible Visual Studio Professional Standard subscriptions; Professional monthly subscriptions do not receive this benefit. Verify the activated subscription rather than inferring entitlement from an IDE licence. Credits are for individual dev/test, not production. [Eligibility](https://learn.microsoft.com/en-us/visualstudio/subscriptions/vs-azure-eligibility), [credit terms](https://azure.microsoft.com/en-us/pricing/member-offers/credit-for-visual-studio-subscribers/).

Search Free is an Azure tier, not a dedicated service entitlement bundled with VS Pro. Current limits are one Free search service per subscription, three indexes, and 50 MB storage, on shared infrastructure without scale-out. Check regional availability and existing Free-service allocation. Use a small representative sample with capacity headroom; do not assume the whole dataset fits. [Search limits](https://learn.microsoft.com/en-us/azure/search/search-limits-quotas-capacity).

| Resource or feature | First-prototype decision |
| --- | --- |
| Azure AI Search | Verified `Free` SKU only; reuse a suitable Free service with a dedicated index where available. Never select Basic, Standard, or consumption-priced/serverless tiers. |
| Application, SQL, media, ingestion | Reuse existing local/development infrastructure. No new Azure compute, database, Blob Storage, or scheduled worker. |
| Azure OpenAI / Foundry models | Do not deploy or call embedding or chat models. Credit-covered inference is still metered usage. |
| Integrated vectorization, enrichment, OCR, image models, agentic retrieval | Disabled/out of scope. No downstream billable dependencies. |
| Semantic ranker | Not requested by this profile. Its free allowance is distinct from the Search Free SKU; do not enable paid billing. [Billing plans](https://learn.microsoft.com/en-us/azure/search/semantic-how-to-enable-disable). |
| Private endpoints, gateways, cloud monitoring ingestion, marketplace services | Do not create/enable them for this milestone. Use existing local operational logs. |

Before any provisioning, upload, or live smoke test:

- Confirm the actual VS Pro subscription, approved region, Free SKU, available capacity, and enabled spending limit. Do not remove the limit, move to pay-as-you-go, or add billing dependencies.
- Inspect any reused index/resource for existing model connections, vectorizers, or skillsets. Empty application settings alone do not prove the resource has no billable dependencies.
- Confirm the end-to-end usage has no metered additions, including applicable data-transfer or diagnostic charges. If price, eligibility, quota, or spending-limit status is unknown, stop Azure setup and use Keyword Retrieval. Do not spend credit to bypass Free-tier limitations.
- Limit credentials to the designated development resource. Runtime needs query access; schema/upload privileges belong to ingestion. Keep secrets outside the repository and browser.
- Check usage after the controlled smoke test. Budgets/alerts observe spending but do not cap it. The credit subscription's spending limit is a backstop, not permission to incur charges; some external services fall outside it. [Spending-limit behavior](https://learn.microsoft.com/en-us/azure/cost-management-billing/manage/spending-limit).

Use **both executable preflight checks and an operator checklist**. Automated checks verify accessible resource facts and reject incompatible settings, including model/vectorization configuration. The operator verifies subscription eligibility, spending-limit status, and billing facts unavailable to the code. Record evidence source and verification time. Unknown required facts block Azure use rather than counting as success; Keyword Retrieval remains usable.

Search API keys do not authorize subscription-management or billing queries. Run those checks separately with an appropriately authorized operator identity, or record the required operator verification. Do not give the Flask runtime administration credentials merely to collect resource status.
This document prohibits additional charges but cannot certify the billing state of an uninspected subscription. Compliance requires those checks. Unavailable Free capacity must leave keyword fallback usable, never trigger a paid upgrade.

## Data handling and Free-tier limitations

The old requirement for private networking on all Azure use conflicts with this zero-cost milestone: Search Free has no private endpoints or IP firewall controls. Use authenticated HTTPS access to its public endpoint only for approved non-sensitive or synthetic sample data. If organization policy requires private-only connectivity even for that sample, Azure validation is blocked under this budget; retain Keyword Retrieval rather than weaken policy or buy infrastructure. [Tier capabilities](https://learn.microsoft.com/en-us/azure/search/search-sku-tier).

ADR-0002 remains in force: current retrieval does not enforce confidentiality, ACLs, or caller identity. The demonstration runs on the workstation against the existing Flask database. Select approved non-sensitive Production Tasks with `enable_rag=true` within the demonstration projects (initially one project). The flag is Task-level, not Project-level. Unflagged non-deleted Production Tasks remain searchable through keyword supplementation and fallback, so that broader content must be appropriate for the demonstration audience. `enable_rag` is an indexing gate, not permission to export data. Do not upload protected enterprise material or describe this as production-secure.

Keep raw questions, source text, snippets, answers, captions, embeddings, secrets, and SDK response bodies out of logs/telemetry. Log backend, fallback state/reason, counts, and technical error category. `RAG_REQUIRE_PRIVATE_NETWORK` and `AZURE_ALLOWED_GEOGRAPHY` are declarations, not verified deployment controls.

## Intended configuration

Use this explicit demonstration profile after following the [setup and operations runbook](../docs/architecture/rag-demo-runbook.md). The checked-in `.env.example` starts with Azure disabled:

```dotenv
RAG_BACKEND=azure_search
RAG_AZURE_ENABLED=true
RAG_SEARCH_FALLBACK_MODE=keyword_on_unavailable
RAG_TOP_K=8
RAG_DISABLE_RAW_CONTENT_LOGGING=true
RAG_REQUIRE_PRIVATE_NETWORK=false
AZURE_SEARCH_ENDPOINT=https://<verified-free-service>.search.windows.net
AZURE_SEARCH_INDEX=atlas-project-rag
AZURE_ALLOWED_GEOGRAPHY=<verified-approved-geography>
AZURE_AUTH_MODE=api_key
AZURE_SEARCH_API_KEY=<query-key-only>
AZURE_OPENAI_ENDPOINT=
AZURE_OPENAI_EMBEDDING_DEPLOYMENT=
AZURE_OPENAI_CHAT_DEPLOYMENT=
```

Use **Search API keys for both workstation and prototype server**. The running Flask process receives only a query key. The separate ingestion/index-administration process receives an admin key through its own environment, never through shared Flask runtime configuration. Current builders both read `AZURE_SEARCH_API_KEY`; launch the processes with different values for that setting. Never silently use an admin key for runtime queries. Administrative resource-status collection belongs in the operator process, not the query-only Flask process.

`backend/config.py` supports loading an optional repository-root `.env`; it does not create it. The repository now includes `.env.example`; copy it to the gitignored root `.env` during local setup. The implementation does not create a real credential file. For workstation setup, create the gitignored `C:\path\to\design-atlas\.env` with the non-secret settings and query key only, or supply configuration through process environment variables. Existing environment variables take precedence, allowing the ingestion process to receive its admin key separately. On the server, supply the query key through the Flask process environment or a protected local configuration file. Do not place the admin key in the server's shared `.env`. Restart after configuration changes. Keep keys out of source control, logs, browser code, command transcripts, and documentation.

The VS Pro benefit identifies the Azure subscription; it is not an API credential. Setup requires activating/verifying the eligible benefit in the Visual Studio subscriptions portal, selecting that subscription in Azure, creating or reusing only a verified Free Search resource, and obtaining the endpoint and keys from the Search resource's Settings > Keys page. Actual activation, resource availability, and credentials remain operational prerequisites, not verified facts. See [benefit activation](https://learn.microsoft.com/en-us/azure/devtest/offer/quickstart-individual-credit) and [Search API keys](https://learn.microsoft.com/en-us/azure/search/search-security-api-keys).

`RAG_REQUIRE_PRIVATE_NETWORK=false` applies only to the approved sample profile. It does not authorize a protected deployment. Leave embedding deployment settings empty even though model-name/dimension defaults exist. Ordinary Azure text search and deterministic answers need no model endpoint.

### Azure-only on/off switch

Implement `RAG_AZURE_ENABLED` as an environment setting read at process startup, **defaulting to false when absent**. Set it explicitly to `true` for the approved demonstration. After the demonstration, set it to `false` and **restart Flask** to load the new value. On the existing IIS deployment, recycle/restart the application process. Editing an environment file alone does not change a running process. Separately launched ingestion/test processes must use the same disabled configuration. This switch does not cancel operations already in progress.

When false, it overrides `RAG_BACKEND=azure_search`: keep Keyword Retrieval and its UI available, displaying Keyword Search labels. Block Azure queries, uploads/rebuilds, live tests, and resource-status network calls before Azure client construction. Local document preparation and local logging may remain available. Preserve task opt-ins, pending refresh markers, and existing Azure index contents. Switching off does not delete indexed data or deprovision resources.

This is an operator environment setting, not an in-app switch. Re-enabling after approval requires deliberately selecting the additional tasks, changing the setting, and restarting. The switch is enforced at query/client construction, ingestion, preflight, and live-test entry points.

### Resource-status text logs

Write UTF-8 text `.log` files under `LOG_ROOT/azure_resources`, normally `shared/logs/azure_resources`, with bounded rotation following existing application conventions. Record UTC time, operation/check type, resource/index identity, observed SKU, document/storage usage when available, readiness, Azure-enabled state, and sanitized failure categories. Record unverified values as unknown; a successful query is not proof of zero cost.

Record preflight/rebuild/live-test status and operation failures. With Azure off, log the disabled state locally without querying Azure. Do not introduce background polling or cloud monitoring resources. Exclude credentials, raw SDK bodies, questions, source text, snippets, and answers. Logs must distinguish observations from operator attestations. Use both executable resource checks and an operator checklist, distinguishing automatically observed facts, operator attestations, and unknown values.

## Comparison with local Ollama and Chroma

Both architectures retain SQL as the source of truth, Content Chunks, citations, and Project Rollup. The local alternative below is not currently implemented by `RAG_BACKEND=local`.

| Concern | Selected Azure first prototype | Alternative: local Ollama + Chroma |
| --- | --- | --- |
| Retrieval storage | Derived text index in Azure AI Search Free. | Derived persistent Chroma collection on existing local hardware. |
| Retrieval method | Azure full-text ranking; no embeddings or semantic ranker. | Embed documents/questions and query Chroma for vector similarity. Lexical/hybrid ranking needs additional design. |
| Embeddings | None. | A local embedding model, for example via Ollama. Use the same model/dimensions at indexing and query time; rebuild vectors when changing models. |
| Answers | Deterministic snippet assembly; no LLM. | Ollama runs a local chat model over retrieved context; grounding and insufficient-evidence behavior need evaluation. |
| Data location | Selected chunks and search questions reach Azure. SQL/media and answer assembly stay on current infrastructure. | With local-only models, embeddings, index, and prompts stay on the machine/internal host. Avoid cloud model endpoints and unintended server exposure. |
| Operations | Microsoft operates search infrastructure; we manage ingestion, schema, credentials, quota, freshness, and fallback. | We operate Chroma persistence/backups, Ollama models, CPU/GPU/RAM capacity, updates, and recovery. |
| Cost | Free SKU and no billable dependencies, subject to verified limits. Cloud inference excluded. | No Azure inference/search bill for fully local operation. Hardware, electricity, storage, and maintenance still cost money; a new GPU is not free. |
| Quality/latency | Text matches and faithful snippets; weaker paraphrase matching and no synthesis. Network/shared capacity affect latency. | Semantic matching and synthesis can help paraphrases; hallucinations and quality depend on models, latency on local hardware. |
| Fallback | Keyword results supplement successful Azure searches; keyword alone serves Azure-off/outage requests. Azure Task cards always appear first. | Needs a new Chroma retriever and Ollama generator with separate retrieval/generation failure policies. |
| Scale/privacy | Small sample within Free quotas; public endpoint; not the protected enterprise target. | Limited by hardware. Local execution still needs access controls, safe logging, and protected persistence. |

Ollama can produce embeddings; Chroma stores and retrieves documents, embeddings, and metadata. Neither replaces SQL publishing. See [Ollama embeddings](https://docs.ollama.com/capabilities/embeddings) and [Chroma introduction](https://docs.trychroma.com/docs/overview/introduction).

A future Azure vector/LLM architecture would add an embedding producer, populated vector fields, hybrid queries, and a model-backed answer generator. That would be more comparable in capability to Ollama/Chroma, but paid models or tiers remain outside this prototype. Adding local Ollama behind Azure Search is also a separate decision, not an acceptance dependency.

## Completion and acceptance

Existing modules cover extraction, Azure client/rebuild/retrieval wiring, keyword fallback, snippet answers, and the response contract. Application work now includes the Azure-only switch, mixed-result provenance and Task-card labels, rebuild failure/readiness handling, and resource-status checks/logs. Remaining operational work is to activate/verify the actual Free resource, supply credentials, run preflight/ingestion, and perform the live demonstration. Planning covers both code changes and the operating procedure, starting on the workstation and documenting transfer to the existing server. Ingestion and Azure access require a matching preflight receipt and operator checklist, with no time-based expiry. Repeat verification after resource, configuration, or operator approval changes. Query-only runtime reads the evidence locally; management inspection is operator-only. Generation runs outside retrieval fallback handlers. Failed rebuilds block Azure queries until a successful rerun. Refresh markers remain recorded rather than automatically cleared in this prototype.

1. Verify sample data and the non-billable resource profile. If unavailable, keep Keyword Retrieval working and report live Azure validation as incomplete.
2. Select Azure as primary while enabled, with keyword supplementation and outage fallback. Demonstrate disabling Azure through the environment switch and restart while keyword search remains usable. Preserve explicit `local` and `disabled` options for tests/development.
3. Run `uv run python scripts/rag_ingest.py` to build documents locally. Only after preflight, `uv run python scripts/rag_ingest.py --upload-azure --maintenance-confirmed` rebuilds the designated development index. Never target a shared production index or clear refresh indications after partial failure.
4. Validate a small Free-tier text index without model deployments or downstream resources. Do not mistake an empty/partial index for successful ingestion.
5. Verify observable acceptance criteria through existing RAG test seams and an explicitly configured live smoke test:
   - Enabled requests show Azure Task cards first and additional keyword tasks second, preserving engine order, deduplicating Task cards by `(project_id, task_no)`, and labelling actual provenance. Distinct tasks from one project remain visible; Project Rollup is preserved separately.
   - Technical Azure outages invoke keyword fallback with the documented metadata.
   - Empty Azure results can be supplemented by keyword matches without an outage claim. Invalid input runs no retrieval; both retrieval paths failing produces an unavailable response.
   - Azure participation requires `enable_rag`; keyword fallback covers non-deleted Production Tasks regardless of that flag. Drafts/deleted tasks are excluded.
   - Stable IDs, projection fields, source links, and Project Rollup are preserved. Home Chat is accessed through the Chat with the data button on the home page.
   - Text-only schema/query construction makes no embedding, chat, semantic-ranker, or other billable feature calls. Answers remain deterministic.
   - Resource-status text logs under `shared/logs/azure_resources` distinguish observed, unknown, and disabled states without content or secrets.
   - Resource inspection confirms Free SKU, enabled spending limit, no new billable dependencies, and no additional metered consumption from the prototype.


Additional demonstration acceptance:

- Azure-off operation, including an absent enablement setting, makes no Azure calls from queries, uploads, live tests, or resource checks. Keyword search/UI remain available; opt-ins and index contents are preserved. Restart behavior is verified.
- Partial deletion/upload failures produce unsuccessful ingestion exit status. Queries and editing resume only after successful rebuild verification.
- A small agreed set of representative questions identifies expected relevant tasks and evaluates retrieval usefulness alongside outage, empty-result, and failed-ingestion scenarios.
- No Azure Blob Storage is used: ingestion pushes text directly from SQL, and media remains on existing storage.
- Runtime uses query keys only on both workstation and server; admin keys are limited to separate ingestion/administrative processes. Both executable preflight and operator verification are required; failures or unknown required facts block Azure use.
- Each engine returns up to eight citations (sixteen maximum before deduplication), without refill queries. Multiple citations can map to one Task card.
- Keyword supplementation failure preserves successful Azure results with explicit partial-status metadata and an operational log entry. Azure-off/unavailable plus keyword failure returns unavailable.
Offline fake-client tests cannot prove live Azure availability, billing, or security configuration. Keyword fallback success alone does not complete the Azure milestone. Production confidentiality/ACLs, private networking, full LLM RAG, incremental indexing, multimodal processing, and Foundry IQ remain separate future work with separate resource decisions.
