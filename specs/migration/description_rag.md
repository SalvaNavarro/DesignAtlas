# RAG Service Architecture Description

## Scope

This document describes how the current repository implements its retrieval augmented generation (RAG) service, how the Chroma vector database is populated and queried, how it relates to the wider Flask application's content database, and how answers and source projects are returned to the user interface. It also proposes more current enterprise-ready alternatives for a multimodal RAG system that can retrieve over text and images.

The observations below are based on the local codebase as inspected on 2026-09-07.

## High-Level Application Shape

The repository is a Flask application with a separate RAG service package:

- `app/` contains the Flask app factory, routes, templates, static JavaScript, and SQLAlchemy content models.
- `services/rag/` contains the RAG database builder, Chroma client, retriever, answer generator, reranker, image caption generator, and visual question-answering support.
- `utility/db_setup/` contains database seeding and source-data extraction utilities.
- `utility/rag_evaluation/` contains RAG benchmark configuration, expected references, and evaluation tooling.

The root route redirects to `/rag`. The `/rag` page has a chat panel and a project thumbnail grid. A user asks a question in the browser, the Flask route sends the question through `services.rag.query.QueryRag`, and the response updates both the chat transcript and the project grid.

## Content Database

The primary application content database is a Flask-SQLAlchemy database configured in `config.py`:

- Production DB URI: `sqlite:///production.db`, resolved by Flask under `instance/production.db`.
- Testing DB URI: `sqlite:///test.db`.

The ORM models are defined in `app/database.py`.

### Tables

#### `category`

Stores project categories.

Fields:

- `id`: integer primary key.
- `name`: unique category name.

Relationships:

- One `Category` has many `Project` rows through `Category.projects`.

#### `project`

Stores the authoritative project metadata and long-form summary text.

Fields:

- `id`: integer primary key.
- `name`: unique project name.
- `category_id`: optional foreign key to `category.id`.
- `confidential`: optional boolean flag, defaulting to `False`.
- `path`: unique relative static path for project assets, for example `projects/000_Project_000/`.
- `summary`: text description used as the source text for the RAG text index.

Relationships:

- One `Project` has many `ProjectImage` rows through `Project.images`.
- One `Project` belongs to `Category` through `Project.category`.

#### `project_images`

Stores image filenames associated with each project.

Fields:

- `id`: integer primary key.
- `project_id`: required foreign key to `project.id`, with cascade delete.
- `file_name`: unique image filename. The seeding logic prefixes the filename with the project id to satisfy uniqueness.

Relationship:

- Each `ProjectImage` belongs to one `Project`.

#### `user`

A placeholder user table.

Fields:

- `id`: integer primary key.
- `name`: unique user name.

The current RAG retrieval path does not use this table.

### Content Seeding

`utility/db_setup/seed.py` populates the application database from project folders under `app/static/projects` in production or `tests/test_rag_db/data/projects` in test mode.

For each project folder, the seeder:

- Creates a project id from the project's position in the folder list.
- Converts the folder name into a display name.
- Stores the Flask-facing asset path as `projects/<folder>/`.
- Reads the first `.txt` file in the folder as the project `summary`.
- Stores every non-`.txt` file as an image in `project_images`, prefixing the filename with `<project_id>_`.

This SQL database is the source of truth for project names, summaries, static asset paths, and the project-to-image relationship. Chroma is a derived retrieval index built from this SQL content.

## Chroma Vector Database

The RAG vector database is a persistent Chroma database. The production store is configured as:

- Folder: `services/rag/db`.
- SQLite metadata file: `services/rag/db/chroma.sqlite3`.
- Chroma client: `chromadb.PersistentClient` with `allow_reset=True`.

The wrapper is `services/rag/client.py::DBClient`. It selects a different Chroma folder based on mode:

- `production`: `services/rag/db`.
- `test`: `tests/test_rag_db`.
- `benchmarking`: `utility/rag_evaluation/bench_rag_db`.

The inspected production Chroma database contains three collections:

| Collection | Embedding dimension | Current row count | Purpose |
| --- | ---: | ---: | --- |
| `text` | 768 | 207 | Text chunks from `project.summary`. |
| `image` | 512 | 213 | Image URI entries embedded by OpenCLIP. |
| `caption` | 768 | 213 | BLIP-generated captions for images, embedded with the same text embedding model as `text`. |

### Embedding Functions

`services/rag/rag_db.py::RagDB._get_embedding` configures two embedding paths:

- Text and captions use Chroma's `OllamaEmbeddingFunction` with `nomic-embed-text` in production.
- Images use Chroma's `OpenCLIPEmbeddingFunction` and Chroma's `ImageLoader`.

The answer-generation LLM is separate from the embedding model. `services/rag/generator.py::Generator` uses LangChain's `ChatOllama` with the production model `llama3.2:latest`.

### Vector Collections and Metadata Schema

Chroma stores collections, embeddings, documents, URIs, and metadata internally across its own SQLite tables and segment folders. The application-facing schema is defined by the payloads passed to `Collection.add()`.

#### `text` collection

Created in `RagDB._create_db()`:

```python
text_db = self.client.create_collection(
    name="text",
    embedding_function=ef_text,
)
```

Rows are created in `RagDB._add_text_to_rag_db()` from `Project.summary` content.

Application-level row shape:

- `id`: string formatted as `<project_id>_<chunk_index>`, for example `22_1`.
- `document`: one text chunk from a project summary.
- `metadata.id`: duplicate of the Chroma id.
- `metadata.project_id`: integer id of the source project in the SQL `project` table.
- `embedding`: 768-dimensional vector generated by Ollama `nomic-embed-text`.

Chunking is performed by `RecursiveCharacterTextSplitter` with:

- `chunk_size=800`.
- `chunk_overlap=80`.
- `length_function=len`.
- `is_separator_regex=False`.

The `services/rag/db/txt/chunks.txt` file is an exported human-readable copy of the chunks and ids. It is used by evaluation configuration as a reference, but it is not the runtime source of truth.

#### `image` collection

Created in `RagDB._create_db()`:

```python
image_db = self.client.create_collection(
    name="image",
    embedding_function=ef_image,
    data_loader=ImageLoader(),
)
```

Rows are created in `RagDB._add_images_to_rag_db()` from `ProjectImageReader` output.

Application-level row shape:

- `id`: image filename as stored by the app database, for example `<project_id>_<image_filename>`.
- `uri`: relative local static file path prefixed as `app/static/<project_image_path>`.
- `document`: empty at insertion time. Chroma may store document metadata internally, but the application relies on the URI and id.
- `embedding`: 512-dimensional OpenCLIP image embedding.

The image metadata is initially built in `RagDB._create_img_docs_from_project()` as a LangChain `Document` with:

- `metadata.project_id`: source SQL project id.
- `metadata.id`: image id.
- `metadata.uri`: static path to the image file.
- `metadata.type`: `image`.

Only `ids` and `uris` are passed into `image_db.add()`, so not all of that metadata is explicitly stored on the Chroma image row in the current code.

#### `caption` collection

Created in `RagDB._create_db()`:

```python
caption_db = self.client.create_collection(
    name="caption",
    embedding_function=ef_text,
)
```

Rows are generated by `services/rag/caption_generator.py::CaptionGenerator.add_captions_to_rag_db()` after images have been added to the `image` collection.

Application-level row shape:

- `id`: same id as the source image row.
- `document`: general image caption generated by BLIP.
- `metadata.img_id`: source image id.
- `metadata.uri`: path to the source image.
- `metadata.caption_general`: generated caption text.
- `embedding`: 768-dimensional vector generated by Ollama `nomic-embed-text` over the caption text.

Caption generation uses `Salesforce/blip-image-captioning-base` via Hugging Face Transformers. The captioning model is loaded in `services/rag/settings_heavy.py`, which intentionally keeps heavy Torch and BLIP imports away from the normal settings object.

### Relationship Between Chroma and the SQL Content Database

The SQL database owns the content. Chroma indexes selected parts of that content for semantic retrieval.

The relationship is maintained through ids, not foreign keys:

- Text chunk ids are `<project_id>_<chunk_index>`. The Flask route later recovers the project id by splitting each source id on `_` and taking the first token.
- Text chunk metadata also stores `project_id`, but the route currently uses the source id string rather than the metadata.
- Image and caption ids begin with the project id because `ProjectImage.file_name` is seeded as `<project_id>_<original_filename>`.
- Image and caption metadata include the image URI. Caption metadata also includes `img_id`.

There is no direct database-level referential integrity between Chroma and SQLite. If a project row is deleted, renamed, or has images changed, the RAG index must be rebuilt or updated to keep ids, paths, and summaries in sync.

## RAG Database Build Flow

The vector database is built by `services/rag/rag_db.py::RagDB`.

A reset flow is usually triggered by running:

```powershell
python -m services.rag --reset true
```

The `Makefile` also wires this into setup targets.

The production build flow is:

1. `RagDB(reset=True, mode="production")` creates a Flask app context so it can query the SQL content database.
2. `clear_db()` calls `self.client.reset()`, wiping the Chroma store for the selected mode.
3. `_create_db()` creates the `text`, `image`, and `caption` collections with their embedding functions.
4. `_add_text_to_rag_db()` reads every project summary from SQL, splits summaries into chunks, and adds chunks to the `text` collection.
5. `_export_chunks_to_file()` writes the newly added text chunks to `services/rag/db/txt/chunks.txt`.
6. `_add_images_to_rag_db()` reads project image paths from SQL and adds image URIs to the `image` collection.
7. `CaptionGenerator.add_captions_to_rag_db()` reads all image URIs from Chroma, opens each image with PIL, creates a BLIP caption, and adds captions to the `caption` collection.

Benchmarking mode is different: it loads text documents from the public RAGBench path configured in `utility/rag_evaluation/benchmarker.py` and skips images and captions.

## Query Flow

The runtime query orchestrator is `services/rag/query.py::QueryRag`.

For each query:

1. `QueryRag.__init__()` creates a Chroma client and opens the existing `text`, `image`, and `caption` collections.
2. It constructs a `Retriever` with those collections.
3. It constructs a `Generator` wrapping `ChatOllama`.
4. `QueryRag.query(question)` calls `Retriever.retrieve_from_query(question)`.
5. Retrieved context documents are joined with separator text.
6. If `use_rewriter=True`, a second `Generator` rewrites the user question for retrieval using domain hints. In production this is disabled.
7. The main `Generator` sends the final question and retrieved context to the local Ollama chat model.
8. `QueryRag.query()` returns `(answer, sources, contexts)`.

### Retrieval Modes

The retriever supports three modes via `settings.rag_type`:

- `text`: query only the `text` collection.
- `image`: query only the `image` collection, then run visual question answering over surfaced images.
- `text_image`: query both text and image collections, combine results, and optionally incorporate captions.

Production currently sets:

- `rag_type = "text"`.
- `model_choice = "llama3.2:latest"`.
- `text_embeddings_model = "nomic-embed-text"`.
- `initial_k_samples = 18`.
- `k_samples = 9`.
- `pre_compute_captions = False`.
- `use_reranker = False`.
- `use_rewriter = False`.

This means the production path is text-only retrieval followed by local Ollama answer generation. The image and caption machinery exists, and the production database contains image and caption collections, but production queries do not use them unless `rag_type` and caption settings are changed.

### Text Retrieval

`Retriever._retrieve_from_text_db()` calls:

```python
self.text_db.query(
    query_texts=query,
    n_results=self.initial_k_samples,
    include=["documents", "uris", "distances", "metadatas"],
)
```

Chroma embeds the plain-text query with the configured Ollama text embedding function and returns nearest chunks. The code sorts by distance and keeps either `initial_k_samples` or `k_samples`, depending on whether reranking is enabled.

### Image Retrieval and VQA

`Retriever._retrieve_from_image_db()` queries the `image` collection with `query_texts=query`. Because the collection uses OpenCLIP, a text query can be embedded into the same CLIP space as images.

The surfaced image URIs are then passed to `services/rag/vqa.py::VQA.generate_visual_question_answers()`. VQA uses `Salesforce/blip-vqa-base` to answer the user's question for each surfaced image. These VQA answers become the text contexts sent to the final LLM.

This is a two-stage multimodal strategy:

- Use CLIP for text-to-image retrieval.
- Use BLIP VQA to convert selected images into question-specific textual context.

### Caption Retrieval

When `pre_compute_captions=True`, `Retriever._use_captions()` queries the `caption` collection with the same user query and combines caption results with text or VQA results.

The code converts distances to normalized similarities with:

```python
similarity = 1 / (1 + distance)
normalized = (similarity - min(similarities)) / (max(similarities) - min(similarities))
```

It then applies the configured weights:

- `text_weight`.
- `img_weight`.
- `caps_weight`.

The current implementation sorts combined results using the weighted values returned by `_combine_similarities()`. Because these values are similarity-like scores, a descending sort would normally be expected. The current code sorts ascending in some paths, which is worth reviewing if multimodal retrieval quality becomes important.

### Reranking

If `use_reranker=True`, `Retriever.retrieve_from_query()` instantiates `services/rag/reranker.py::Reranker`.

The reranker uses a Hugging Face Sentence Transformers `CrossEncoder`, defaulting to:

```text
cross-encoder/ms-marco-MiniLM-L-6-v2
```

It scores `(query, document)` pairs and sorts by score descending. Production disables this, likely to avoid local latency.

## Answer Generation

`services/rag/generator.py::Generator` creates a LangChain `ChatOllama` model:

```python
self.model = ChatOllama(model=self.settings.model_choice)
```

The answer prompt is intentionally simple:

```text
Read the below context:
{context}

Answer the question based only on the information in the above context:
{question}
```

The model is expected to answer only from the retrieved context. There is no explicit citation formatting in the prompt. Citations are instead used internally by the Flask route to identify source projects for the UI grid.

## Flask and Browser Response Flow

The chat endpoint is `app/routes/main.py::rag()`.

### GET `/rag`

A normal page load renders:

- `header.html`.
- `rag.html`.
- `footer.html`.

`create_rag_interface()` initially loads all project ids from the SQL database, calls `get_projects()`, and renders the project thumbnail grid.

### POST `/rag`

The browser sends JSON:

```json
{"message": "user question"}
```

The Flask route:

1. Reads `message` from the JSON body.
2. Lazily imports `RagSettings` and `QueryRag`.
3. Instantiates production settings and a fresh `QueryRag` object.
4. Calls `query_rag.query(query)`.
5. Extracts `answer`, `src`, and contexts from the returned tuple.
6. Converts source ids into project ids using `int(s.split("_")[0])`.
7. Deduplicates project ids with a `set`.
8. Returns JSON:

```json
{
  "answer": "generated answer text",
  "project_ids": [22, 1, 6]
}
```

Important consequence: the API response does not return chunk ids, raw contexts, distances, captions, image URIs, or citation snippets to the browser. It returns only the generated answer and the deduplicated project ids.

### GET `/rag/projects?ids=...`

After receiving project ids, the browser calls:

```text
/rag/projects?ids=22,1,6
```

The Flask route:

1. Parses ids from the query string.
2. Calls `get_projects(project_ids)`.
3. Looks up each project's first image as its hero image.
4. Looks up each project name and category id.
5. Renders `project_thumbs.html`.

### Browser JavaScript

The browser logic is in `app/static/js/functions.js`.

`processSend()`:

1. Reads the input text.
2. Adds the user message to the chat panel.
3. Calls `sendMessage(text)`.
4. Adds `data.answer` to the chat panel.
5. Calls `updateGrid(data.project_ids)` if any ids were returned.

`sendMessage()` posts to `/rag` and parses the JSON response.

`updateGrid()` fetches the server-rendered thumbnail partial and replaces the `#grid` element's HTML.

## Current Strengths

- The app has a clear separation between SQL source content and vector retrieval indexes.
- RAG can be rebuilt reproducibly from the SQL content database.
- The id scheme makes it easy to map retrieved chunks back to projects.
- The implementation supports text-only, image-only, and text-image retrieval modes.
- The local-first stack can run without sending content to a hosted LLM provider.
- Evaluation assets exist, including expected sources and benchmark configurations.

## Current Limitations and Risks

- A new `QueryRag` and `ChatOllama` wrapper are instantiated per POST request, which adds avoidable latency.
- Production settings are text-only even though image and caption collections are built.
- The browser receives project-level source ids only, not citations, snippets, scores, or chunk-level provenance.
- Chroma and SQLite are not transactionally linked. Content changes require careful index refresh or rebuild.
- The current RAG index does not store access-control metadata beyond `project_id`, so the `confidential` flag is not enforced during retrieval.
- Image rows are inserted with ids and URIs only; richer image metadata is built in Python but not fully persisted into the Chroma image collection.
- Local BLIP and VQA models add heavy startup and inference costs when image retrieval modes are enabled.
- Reranking and query rewriting are implemented but disabled in production.
- The multimodal score-combination path should be reviewed before production use because normalized similarities appear to be sorted ascending in places where descending order would be expected.
- `set()` deduplication of project ids discards ranking order in the Flask response.
- The answer prompt does not require structured citations, so the chat answer may not expose which snippets supported it.

## More Current Technology Options for Text and Image RAG

The most direct modernization is to move from an embedded local vector database plus local orchestration to a managed retrieval layer with hybrid search, multimodal indexing, identity-aware access control, and hosted frontier models. The right choice depends on whether the priority is enterprise governance, latency/cost control, multimodal quality, or local/offline operation.

### Option A: Microsoft Foundry IQ and Azure AI Search

For an enterprise-safe Microsoft-first setup, use Microsoft Foundry IQ backed by Azure AI Search.

Microsoft describes Foundry IQ as a managed knowledge layer for enterprise data. It can connect a knowledge base to sources such as Azure Blob Storage, SharePoint, OneLake, and web data; automate chunking, vector embedding generation, and metadata extraction; run keyword, vector, or hybrid queries; and enforce permissions through Microsoft Entra identity, ACL synchronization, and Microsoft Purview sensitivity labels where supported.

Recommended shape:

- Store source project documents and extracted image assets in Azure Blob Storage, SharePoint, or OneLake.
- Use Azure AI Search indexes as the retrieval substrate.
- Use Foundry IQ knowledge bases to group one or more knowledge sources.
- Use Foundry Agent Service, Microsoft Agent Framework, or a custom Flask/FastAPI app to call the knowledge base API.
- Use managed identity and role-based access control instead of API keys for production.
- Forward the signed-in user's Microsoft Entra token for query-time ACL enforcement where permission-protected sources are used.

Why this is preferable for enterprise RAG:

- It replaces hand-maintained vector-store refresh logic with managed indexers and scheduled refresh.
- It supports hybrid retrieval rather than vector-only nearest-neighbor search.
- It provides a clearer path to document-level permissions and auditability.
- It can return grounded answers with citations instead of only project ids.
- It can be reused by multiple agents or applications instead of being coupled to one Flask route.

Relevant Microsoft documentation:

- Foundry IQ overview: https://learn.microsoft.com/en-us/azure/ai-foundry/agents/concepts/what-is-foundry-iq
- Connect agents to Foundry IQ knowledge bases: https://learn.microsoft.com/en-us/azure/ai-foundry/agents/how-to/tools/knowledge-retrieval?view=foundry
- Azure AI Search integrated vectorization: https://learn.microsoft.com/en-us/azure/search/vector-search-integrated-vectorization

### Option B: Azure AI Search Directly, Without Foundry IQ

If the application should keep a custom chat UI and Flask orchestration, Azure AI Search can replace Chroma directly.

Recommended index design:

- One index for normalized project chunks and visual assets, or separate indexes for text chunks and visual assets.
- Fields for `project_id`, `project_name`, `category_id`, `confidential`, `source_path`, `asset_uri`, `chunk_id`, `content_type`, `chunk_text`, `caption_text`, `page_or_image_index`, and timestamps.
- Vector fields for text embeddings, caption embeddings, and optional image embeddings.
- Filterable fields for category, confidentiality, ACLs, and source type.
- Hybrid search using BM25 keyword retrieval plus vector retrieval plus semantic ranking.

Azure AI Search supports integrated vectorization during indexing and query time. Microsoft's documentation lists Azure OpenAI embedding models, custom web API embeddings, Azure Vision multimodal embeddings, and Microsoft Foundry model catalog vectorizers as supported vectorization paths. It also notes that Azure AI Search underpins Foundry IQ.

For text-heavy RAG, use Azure OpenAI embedding models such as `text-embedding-3-small` or `text-embedding-3-large` through Azure AI Search integrated vectorization.

For multimodal RAG, use one or both of these patterns:

- Verbalize images into text with an LLM or image analysis model, store that text as searchable and vectorized caption content, and use it for grounded answers with citations.
- Embed images directly with a multimodal embedding model so text and images can be searched in a shared vector space, especially for visual similarity or image-to-image retrieval.

Relevant Microsoft documentation:

- Azure AI Search vector search overview: https://learn.microsoft.com/en-us/azure/search/vector-search-overview
- Multimodal search concepts: https://learn.microsoft.com/en-us/azure/search/multimodal-search-overview
- Configure vectorizers: https://learn.microsoft.com/en-us/azure/search/vector-search-how-to-configure-vectorizer

### Option C: Microsoft Foundry Models for Frontier LLMs

As of the Microsoft documentation inspected on 2026-09-07, Azure AI Foundry Models lists GPT-5 series models among Azure OpenAI models, and Microsoft Foundry model router documentation lists frontier OpenAI models including `gpt-5`, `gpt-5-mini`, `gpt-5-nano`, `gpt-5-chat`, `gpt-5.2`, `gpt-5.3-chat`, `gpt-5.4`, and `gpt-5.5`, subject to region, model availability, registration, and preview restrictions.

Recommended model use:

- Use a smaller frontier model, for example a mini class model, for high-volume query rewriting, retrieval planning, and answer synthesis when latency and cost matter.
- Use a larger frontier model for difficult synthesis, multimodal reasoning, or low-volume expert workflows.
- Use model router only where dynamic model choice is operationally acceptable and traceability/cost controls are configured.
- Keep embeddings on a stable embedding model rather than changing embedding deployments frequently, because re-embedding the corpus is required when vector dimensions or embedding spaces change.

Relevant Microsoft documentation:

- Models available in Azure AI Foundry Models: https://learn.microsoft.com/en-us/azure/ai-foundry/model-inference/concepts/models?view=azureml-api-2
- Microsoft Foundry model router: https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/model-router

### Option D: Enterprise Vector Database Alternatives

If the project does not need Foundry IQ's managed knowledge-base layer, the following vector-store options are more production-oriented than an embedded Chroma folder:

- Azure AI Search: best Microsoft-native choice for enterprise RAG because it combines vector, keyword, hybrid search, semantic ranking, managed identity, indexers, filters, and integrations with Foundry.
- PostgreSQL with `pgvector`: good when the application already depends on Postgres and needs transactional consistency between content records and embeddings. It is simpler to operate than a separate vector system but usually requires more work for high-end hybrid ranking and large-scale ANN tuning.
- Qdrant: efficient open-source vector database with payload filters and strong local/container deployment options. Good for self-hosted or private-network deployments.
- Milvus or Zilliz: useful at larger vector scale or where distributed vector search is a primary requirement.
- Weaviate: useful when schema-rich vector search and hybrid search are desired in a standalone vector database.

For this codebase, Azure AI Search is the cleanest enterprise target because the app already has structured metadata that maps well to searchable/filterable fields, and Microsoft Foundry can consume the same retrieval layer.

## Recommended Target Architecture

A robust enterprise multimodal version of this app would use the SQL database only for application-specific UI state and domain entities, and use a managed search index for retrieval.

Recommended flow:

1. Keep `project`, `category`, and `project_images` as authoritative application tables, ideally in Azure SQL or PostgreSQL rather than local SQLite.
2. Store source documents and project images in Azure Blob Storage, SharePoint, or OneLake, depending on governance requirements.
3. Create an ingestion pipeline that extracts text, image references, OCR, captions, and document metadata.
4. Index chunks and assets into Azure AI Search with stable ids and filterable metadata.
5. Include fields for authorization, such as ACLs, Entra object ids, groups, sensitivity labels, and `confidential` state.
6. Use Azure AI Search integrated vectorization for text and image embeddings where possible.
7. Use hybrid retrieval with semantic ranking and optional reranking rather than vector-only retrieval.
8. Generate answers with an Azure OpenAI model in Microsoft Foundry, returning structured citations.
9. Return both `answer` and `citations` to the UI, where each citation includes `project_id`, `chunk_id`, `source_uri`, `snippet`, `score`, and `content_type`.
10. Refresh the project grid from ordered citations, preserving ranking instead of deduplicating through an unordered set.

Suggested response schema:

```json
{
  "answer": "...",
  "citations": [
    {
      "project_id": 22,
      "project_name": "...",
      "chunk_id": "22_1",
      "content_type": "text",
      "snippet": "...",
      "source_uri": "...",
      "score": 0.87
    }
  ],
  "project_ids": [22, 1, 6]
}
```

This preserves the current UI behavior while adding enough provenance for trustworthy RAG answers.

## Practical Migration Path

A low-risk migration can be staged:

1. Improve the current local implementation first: preserve ranking order in `project_ids`, return citations/snippets, persist richer image metadata, and cache `QueryRag` or its model clients instead of rebuilding them per request.
2. Add ACL-aware metadata to the content model and Chroma records, even before moving to a managed vector store.
3. Replace Chroma retrieval with Azure AI Search while keeping the same Flask route and UI contract.
4. Add hybrid text retrieval and semantic ranking.
5. Add image caption indexing, OCR, and direct multimodal image embeddings.
6. Move answer generation from Ollama to a Foundry-hosted Azure OpenAI model where enterprise governance, reliability, and model quality justify the change.
7. For agentic workflows, wrap the retrieval layer as a Foundry IQ knowledge base and connect it to Foundry Agent Service or Microsoft Agent Framework.

## Summary

The current RAG system is a local-first architecture. A SQLAlchemy SQLite database stores projects, summaries, and image paths. A separate persistent Chroma database derives three semantic indexes from that content: text chunks, image embeddings, and generated captions. Runtime queries open those Chroma collections, retrieve relevant contexts, pass the contexts to a local Ollama chat model, and return an answer plus source project ids to the Flask UI. The browser displays the answer in chat and refreshes the project thumbnail grid based on those source ids.

For a modern enterprise multimodal RAG system, the strongest Microsoft-aligned path is Azure AI Search plus Microsoft Foundry IQ and Foundry-hosted Azure OpenAI models. This would add managed ingestion, integrated vectorization, hybrid retrieval, multimodal support, identity-aware access controls, citations, and access to current frontier LLMs while preserving the app's existing project-oriented user experience.
