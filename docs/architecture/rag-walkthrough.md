# RAG Implementation Walkthrough

This document describes the RAG implementation currently present in the repository. It is intended as a code-reading guide for developers learning the system.

The implementation should be read alongside [specs/RAG.md](../../specs/RAG.md). The sections marked **Observed** describe code that exists today. The sections marked **Spec intent** describe the target behavior and are not claims that the current code already provides it.

## What the system does today

The current pipeline is:

1. Read tasks and their content blocks from the SQLAlchemy database.
2. Convert task metadata, text, image captions, and video captions into stable `RagChunk` values.
3. For a request to `/api/rag`, select either the Keyword Retrieval backend or the Azure AI Search retriever from `RAG_BACKEND`; when Azure is technically unavailable and `RAG_SEARCH_FALLBACK_MODE=keyword_on_unavailable`, use Keyword Retrieval Fallback.
4. Map retrieved chunks into `RagCitation` values.
5. Pass those citations to `SimpleRagAnswerGenerator`, which concatenates up to three retrieved snippets.
6. Return the generated text, citations, project IDs deduplicated in retrieval order, and retrieval metadata showing the serving backend and fallback state.

There is no chat-model call in the current answer generator. The Azure path can use Azure AI Search integrated vectorization when configured, but the answer remains local and deterministic.

## Module map

### `backend/services/rag/types.py`

This module defines the shared data contracts:

- `RagChunk` is the internal/indexing representation of one searchable piece of task content. It contains the stable `chunk_id`, project/task identity, names, `category_id`, `content_type`, text, `source_uri`, and optional `asset_uri` and `updated_at`.
- `RagCitation` is the retrieval result exposed to the API. `to_dict()` converts it to JSON-compatible data.
- `RagAnswer` combines an answer and citations. `ordered_project_ids()` keeps the first occurrence of each project ID, preserving citation ranking.

The current citation shape includes task-oriented fields (`task_no` and `task_name`) in addition to the project rollup. The API does not expose `asset_uri`, `category_id`, or `updated_at` from a citation.

### `backend/services/rag/chunking.py`

`build_rag_chunks()` is the database-to-chunk entry point. It queries `Task` rows ordered by `project_id` and `task_no`, then calls `_chunks_for_task()` for each task.

`_chunks_for_task()` performs one query for the task's `Block` rows and creates:

- a `metadata` chunk containing project name/year/client/collaborators, task name/year, and category name;
- chunks for each `Text` row in each block;
- `image_caption` chunks for each `Image.caption`;
- `video_caption` chunks for each `Video.caption`.

Text and captions are normalized by collapsing whitespace. `_split_into_chunks()` uses `CHUNK_SIZE = 800` and `CHUNK_OVERLAP = 80`. `_chunk_id()` produces IDs of the form `{project}_{task}_{block}_{content_type}_{source_ordinal}_{chunk_index:04d}`. The source ordinal is the persisted text, image, or video number, so rebuilding unchanged database content produces stable IDs.

Image and video chunks also get an asset URL from `build_production_asset_url()` in `backend/services/content_blocks.py`. All chunks use a task URL such as `/tasks/{project_id}/{task_no}` as `source_uri`.

Database access is direct in this module: it uses `db.session.scalars(select(...))` from `backend.extensions`, rather than the selection helpers in `backend/repositories.py`. The current implementation performs a task query followed by block/content queries, so large datasets may result in many database round trips.

### `backend/services/rag/retrievers.py`

`RagRetriever` is the abstract adapter boundary. Its important method is:

```python
search(question: str, *, user_context: dict | None = None) -> list[RagCitation]
```

`LocalRagRetriever.search()` is the Keyword Retrieval implementation. It tokenizes the question with `TOKEN_RE`, rebuilds Keyword Retrieval chunks from SQL, scores chunks by matching token counts in project name, task name, content type, and chunk text, then sorts by descending score and chunk ID. It returns up to `RAG_TOP_K` citations. It does not use embeddings, Chroma, Ollama, or `user_context`; the configured local backend and Keyword Retrieval Fallback are deterministic keyword search paths. Keyword Retrieval searches all non-deleted Production Tasks, while Azure RAG chunking remains gated by `enable_rag=true`.

`AzureSearchRagRetriever.search()` calls an injected or configured Azure `SearchClient`. It sends `search_text`, `top`, and a selected field list. If `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` is configured, `_build_integrated_vector_query()` creates an Azure `VectorizableTextQuery` for `content_vector`, allowing Azure AI Search to perform query-time vectorization alongside the lexical query. The result mapping function `_citation_from_azure_result()` converts Azure fields and `@search.score` into a `RagCitation`.

`build_retriever()` selects `LocalRagRetriever` for `RAG_BACKEND=local` and `AzureSearchRagRetriever` for `RAG_BACKEND=azure_search`. Any other value raises `RagBackendUnavailable`.

### `backend/services/rag/ingestion.py`

`build_index_documents()` converts every chunk from `build_rag_chunks()` to an Azure document dictionary. The current document fields are `id`, `project_id`, `task_no`, `project_name`, `task_name`, `category_id`, `content_type`, `chunk_text`, `source_uri`, `asset_uri`, and `updated_at`.

`build_index_schema()` returns the task/content-oriented schema description. It defines searchable project/task names and chunk text, filterable IDs and content type, retrievable source and asset URLs, and sortable/filterable `updated_at`. When both Azure OpenAI endpoint and embedding deployment settings are present, it adds the `content_vector` field and the HNSW/profile/vectorizer configuration for integrated vectorization.

`rebuild_azure_search_index()` is the full rebuild operation. It creates or updates the index schema, repeatedly searches for existing IDs and deletes them in batches, then uploads the new documents in batches of up to `DEFAULT_UPLOAD_BATCH_SIZE` (1000). It returns counts for uploaded documents, batches, deleted documents, and upload failures. The deletion loop is intentionally repeated so an index with more than one batch of old documents is cleared.

`upload_to_azure_search()` is the public upload wrapper. `scripts/rag_ingest.py` calls it when invoked with `--upload-azure`; without that flag the script only builds local document payloads and prints their count.

### `backend/services/rag/azure_clients.py`

This module constructs Azure SDK clients from Flask configuration:

- `build_search_client()` creates an Azure `SearchClient` for document operations.
- `build_index_admin_client()` creates a `SearchIndexClient` for schema operations.
- `build_azure_search_credential()` selects `AzureKeyCredential` for `AZURE_AUTH_MODE=api_key` or `DefaultAzureCredential` for `managed_identity`.
- `assert_azure_search_configured()` validates settings without constructing a search client.

`_validated_config()` requires raw-content logging to be disabled, an endpoint, an index name, an approved geography, and a supported auth mode. API-key mode also requires `AZURE_SEARCH_API_KEY`.

The code validates that `RAG_REQUIRE_PRIVATE_NETWORK` exists in configuration, but it does not inspect Azure networking or enforce that flag. The real Azure clients are therefore configuration-wired, not a proof that the deployed resource has private endpoints or the required RBAC/network controls.

### `backend/services/rag/generators.py`

`RagAnswerGenerator` is the answer-generation boundary. `SimpleRagAnswerGenerator.generate()` returns a fixed insufficient-material message when there are no citations; otherwise it concatenates up to three unique citation snippets in the format `project / task: snippet`.

`build_answer_generator()` currently always returns `SimpleRagAnswerGenerator`. This keeps generation separate from retrieval, but Azure chat generation and the spec's grounded prompt are not implemented yet.

### `backend/services/rag/service.py`

`answer_question()` orchestrates retrieval and generation. It accepts optional `retriever`, `fallback_retriever`, and `answer_generator` arguments, which provide the test seam and allow future implementations to be swapped in. It selects defaults through `build_retriever()` and `build_answer_generator()`, passes the question to the retriever, then passes the resulting citations to the generator. If Azure AI Search is selected and fails with a technical availability error while `RAG_SEARCH_FALLBACK_MODE=keyword_on_unavailable`, it uses Keyword Retrieval Fallback instead of returning a hard failure. Successful empty Azure results do not fall back.

The service logs only backend name and counts for successful queries. On failure it logs the backend and exception class, then re-raises the original exception. It does not log the question, retrieved snippets, answer, embeddings, or captions.

### `backend/services/rag/__init__.py`

This package exports `answer_question` as its small public entry point.

## End-to-end request flow

The two HTTP routes share the same implementation. `backend/api.py` registers `/api/rag` on the `api_bp` blueprint and registers the compatibility route `/rag` with `register_legacy_rag_route()`.

`query_rag()` reads JSON, requires `message` to be a non-empty string, strips surrounding whitespace, and calls `answer_question()`. `RagBackendUnavailable` becomes a 503 response with `error = "rag_unavailable"`. Successful responses contain:

```json
{
  "answer": "...",
  "citations": [
    {
      "project_id": "0888",
      "task_no": 0,
      "project_name": "Design Atlas",
      "task_name": "Habitat",
      "chunk_id": "0888_0_1_text_0_0000",
      "content_type": "text",
      "snippet": "...",
      "source_uri": "/tasks/0888/0",
      "score": 2.1
    }
  ],
  "project_ids": ["0888"],
  "retrieval": {
    "backend": "azure_search",
    "fallback": false,
    "reason": null
  }
}
```

The frontend can continue to use `answer` and `project_ids`; citations are additional response data. `project_ids` are derived from citation order by `RagAnswer.ordered_project_ids()`, so repeated chunks from a project do not duplicate its thumbnail/project entry.

For validation failures the route returns 400. For an unavailable configured backend it returns 503. Other exceptions from retrieval or generation are re-raised from the route and are handled by Flask's normal error handling, rather than being converted to a RAG-specific response.

## Ingestion and retrieval data flow

```mermaid
flowchart TD
    DB[(SQLAlchemy database)] --> T[Task rows]
    T --> B[build_rag_chunks]
    B --> C[RagChunk values]
    C --> L[LocalRagRetriever\nkeyword scoring]
    C --> D[build_index_documents]
    D --> R[rebuild_azure_search_index]
    R --> S[(Azure AI Search index)]
    Q[POST /api/rag or /rag] --> V[query_rag validation]
    V --> O[answer_question]
    O --> BR[build_retriever]
    BR --> L
    BR --> A[AzureSearchRagRetriever]
    A --> S
    S --> A
    A --> CC[RagCitation mapping]
    L --> CC
    CC --> G[SimpleRagAnswerGenerator]
    G --> RA[RagAnswer]
    RA --> API[answer + citations + ordered project_ids + retrieval metadata]
```

The database is the source of truth. Azure AI Search is derived state built by the explicit ingestion command. Local retrieval bypasses Azure and rebuilds chunks from the database at query time. Azure retrieval reads the derived index and does not query SQL to reconstruct the answer.

## Configuration and dependencies

`backend/config.py` loads environment variables into the Flask `Config` class. Relevant defaults include `RAG_BACKEND=local`, `RAG_SEARCH_FALLBACK_MODE=disabled`, `RAG_TOP_K=8`, `RAG_DISABLE_RAW_CONTENT_LOGGING=true`, `AZURE_AUTH_MODE=managed_identity`, and `AZURE_SEARCH_INDEX=atlas-project-rag`. Server deployment scripts set `RAG_SEARCH_FALLBACK_MODE=keyword_on_unavailable` for the deployed runtime. Azure endpoint, geography, and API key values are empty unless supplied. Embedding model and dimensions default to `text-embedding-3-small` and `1536`.

`backend/__init__.py:create_app()` loads `Config`, initializes `db`, imports models, and creates the database tables. RAG code relies on Flask's application context for `current_app.config`, `current_app.logger`, and the SQLAlchemy session.

The Azure implementation depends on `azure-search-documents` and `azure-identity`. The local path only needs the existing Flask/SQLAlchemy application and has no Azure credential requirement. Azure SDK calls are kept behind client construction and injectable fake clients are used in tests, so most unit tests do not make network calls.

## Error handling and observability

- Empty or non-string messages are rejected with HTTP 400.
- Unsupported backends and unavailable/misconfigured Azure access use `RagBackendUnavailable` or `AzureSearchConfigurationError`; the API maps the former to HTTP 503.
- Index rebuild errors are logged with index name and exception type, then re-raised. Upload result objects are counted for failed items, but individual failed documents are not retried by this layer.
- Query success logs backend, citation count, and distinct project count. Query failure logs backend and exception type.
- The RAG logging tests assert that raw prompts, snippets, answers, captions, and embeddings are not written by the RAG service/ingestion paths.

## Interfaces and extension points

The main seams are deliberately small:

- `RagRetriever.search()` separates HTTP/orchestration from the retrieval store.
- `RagAnswerGenerator.generate()` separates retrieval from synthesis.
- `build_retriever()` and `build_answer_generator()` are configuration/factory points.
- `answer_question(..., retriever=..., fallback_retriever=..., answer_generator=...)` allows unit tests and future adapters to inject implementations.
- `rebuild_azure_search_index(..., index_admin_client=..., search_client=...)` allows Azure indexing behavior to be tested with fake clients.

## Implemented, incomplete, and planned

### Implemented in observed code

- Shared chunk, citation, answer, retriever, and generator contracts.
- `/api/rag` and legacy `/rag` routes with `answer`, `project_ids`, citations, and retrieval metadata.
- Database-backed task metadata, text, existing image captions, and video captions.
- Stable task/content-oriented chunk IDs and project rollup deduplication.
- Keyword Retrieval under `RAG_BACKEND=local` and Keyword Retrieval Fallback for unavailable Azure retrieval when enabled.
- Azure Search client wiring, schema construction, full rebuild, batch upload, and result mapping.
- Conditional Azure AI Search integrated vectorization configuration and vector query creation.
- Count-only RAG logging and env-gated Azure smoke-test scaffolding.
- Unit tests using fake clients for chunking, API shape, metadata, dedupe, Azure mapping, rebuild behavior, configuration, logging, and vectorization plumbing.

### Incomplete or currently weaker than the specification

- Confidentiality is not implemented. `build_rag_chunks()` explicitly includes confidential projects, `RagChunk` has no `confidential` field, Azure documents do not index it, and `AzureSearchRagRetriever` sends no confidentiality filter. This is the most important behavior gap before real protected content is indexed.
- `user_context` is accepted by the interface but ignored by both retrievers. There is no caller identity, ACL metadata, or permission-aware filtering.
- `RAG_REQUIRE_PRIVATE_NETWORK` is configured but not enforced in application code. Private endpoints, public-network settings, RBAC, encryption, approved deployment geography, and Azure resource policy remain deployment responsibilities and have not been verified by this code.
- Azure integrated vectorization is conditional schema/query plumbing. It is covered by fake-client tests, but the repository does not prove that a real Azure index with the generated schema can be created and queried.
- The current answer generator is not an LLM and does not apply the spec's grounded prompt. `AZURE_OPENAI_CHAT_DEPLOYMENT` is configuration-only.
- The ingestion script has no cost preflight, Azure budget setup, resource tagging, or provisioning guardrail. It uploads to an already configured index.
- The current `RagCitation` does not expose `asset_uri`, and the current schema omits the spec's `confidential` field. The implementation uses `image_caption` and `video_caption` content types rather than the spec's example `caption` type.
- The `local` backend does not preserve the old Chroma/Ollama implementation described in the specification; it is the deterministic Keyword Retrieval path.

### Explicitly planned or out of scope for the current prototype

- Azure-hosted answer generation behind the existing generator boundary.
- OCR and image embeddings/Vision-based retrieval.
- Full document ACL metadata and identity-aware retrieval.
- Foundry IQ evaluation for shared enterprise knowledge bases.
- Incremental indexing based on `updated_at` or content hashes.
- Production Azure landing-zone/networking and cost-management automation.

The current code therefore demonstrates the application boundary and a workable local/Azure retrieval prototype, but it should be treated as development infrastructure until confidentiality filtering and the required Azure data-boundary controls are implemented and verified.

## Related tests and commands

RAG tests live under `tests/backend/test_rag_*.py`. The main development command is:

```text
uv run python scripts/rag_ingest.py
```

This builds local Azure-shaped documents without uploading. `uv run python scripts/rag_ingest.py --upload-azure` performs the configured destructive full rebuild, so it should only be run against an explicitly designated development index. The real Azure smoke test is skipped unless its required environment variables are present.
