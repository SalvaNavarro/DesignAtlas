# RAG Prototype Remediation Spec

Triage label: `ready-for-agent`

## Problem Statement

The current RAG Prototype is only partially implemented. It has a service package, a local keyword retriever, citation types, and an API route, but it does not yet satisfy the intended Azure Search milestone or the current application model. The original RAG specification assumed a legacy project-summary source, while Design Atlas now has a Migrated Content Model made of projects, tasks, blocks, text, image captions, and video captions.

The project owner needs a remediation plan that turns the current prototype into a testable Azure indexing and retrieval milestone without restoring the legacy summary model, without implementing direct image retrieval, and without enforcing confidentiality status for now.

## Solution

Remediate the RAG Prototype around the Migrated Content Model. The prototype will build stable Content Chunks from current SQL content, upload those chunks into a task/content-oriented Azure Search index, retrieve ranked citations from Azure Search, and use Project Rollup to return ordered project IDs for the existing browser experience.

The local backend remains a simple keyword fallback for development and tests. It should be named and configured honestly as `local`, not `chroma`. Answer generation stays local and simple until Azure indexing and retrieval are verified. Both the modern API route and the temporary compatibility route should return the same response shape.

Confidentiality status is intentionally ignored for this remediation phase. This is a temporary override of the older security requirements and must be revisited before any protected deployment.

## User Stories

1. As a Design Atlas user, I want to ask a RAG question and receive an answer, so that I can explore project and task content conversationally.
2. As a Design Atlas user, I want RAG results to include cited source snippets, so that I can see which content informed the answer.
3. As a Design Atlas user, I want project thumbnails to be ordered by retrieval relevance, so that the most relevant work appears first.
4. As a Design Atlas user, I want the existing project-grid behavior to continue working, so that the RAG remediation does not break the current browsing experience.
5. As a Design Atlas user, I want both current text content and existing captions to be searchable, so that available task material can be found without waiting for multimodal retrieval.
6. As a Design Atlas maintainer, I want the RAG Prototype to use the Migrated Content Model, so that retrieval follows the current publishing workflow.
7. As a Design Atlas maintainer, I want stable Content Chunk IDs, so that repeated rebuilds produce predictable index documents.
8. As a Design Atlas maintainer, I want chunk metadata to identify the source task and project, so that citations and Project Rollup do not depend on parsing IDs.
9. As a Design Atlas maintainer, I want a local keyword backend, so that RAG can be developed and tested without Azure credentials.
10. As a Design Atlas maintainer, I want the local backend to be named `local`, so that the code does not imply Chroma support that is not implemented.
11. As a Design Atlas maintainer, I want a real Azure Search ingestion path, so that the prototype can build a dev index from SQL content.
12. As a Design Atlas maintainer, I want a full dev rebuild command, so that stale prototype indexes can be replaced predictably.
13. As a Design Atlas maintainer, I want upload batching, so that indexing works for more than trivial content sets.
14. As a Design Atlas maintainer, I want Azure retrieval mapped into shared citation objects, so that API behavior is independent of the search backend.
15. As a Design Atlas maintainer, I want fake-client tests for Azure behavior, so that most verification remains fast and offline.
16. As a Design Atlas maintainer, I want an optional Azure smoke test, so that real cloud integration can be checked only when credentials are available.
17. As a Design Atlas maintainer, I want answer generation to remain behind a boundary, so that Azure chat generation can be added after retrieval works.
18. As a Design Atlas maintainer, I want the simple answer generator to use only retrieved snippets, so that prototype answers stay grounded.
19. As a Design Atlas maintainer, I want both the API route and compatibility route to share the same logic, so that route support does not duplicate behavior.
20. As a Design Atlas maintainer, I want no raw chunk text or prompts in operational logs, so that future security work starts from a cautious logging posture.
21. As a Design Atlas maintainer, I want the existing non-RAG test failure tracked separately, so that RAG remediation is not blocked by unrelated deployment manifest drift.
22. As a future security reviewer, I want the temporary confidentiality override documented, so that it is not mistaken for production-ready access control.
23. As a future RAG implementer, I want direct image embeddings, OCR, and Vision retrieval excluded from this milestone, so that the first Azure milestone stays focused.
24. As a future RAG implementer, I want the Azure index to be task/content-oriented while preserving project metadata, so that retrieval quality and UI rollup can both work.
25. As a future RAG implementer, I want integrated vectorization preferred where available, so that the app does not take on unnecessary embedding plumbing.

## Implementation Decisions

- The RAG Prototype indexes the Migrated Content Model rather than restoring the legacy project-summary model.
- Content Chunks are derived from task metadata, text blocks, image captions, and video captions.
- Existing captions are treated as text content. Direct image retrieval, image embeddings, OCR, and Vision-based retrieval are not part of this milestone.
- Content Chunk IDs keep the richer current shape and are standardized around project, task, block, content type, source ordinal, and chunk index.
- The Azure Search index is task/content-oriented and includes enough project metadata for Project Rollup.
- Project Rollup deduplicates ranked citations into ordered project IDs after retrieval ranking is preserved.
- The backend supports `local` and `azure_search` RAG backends. `chroma` is not advertised unless a real Chroma adapter is restored later.
- The local backend remains keyword-based for development and automated tests.
- Azure indexing and Azure retrieval are the next milestone. Azure answer generation is deferred until retrieval works.
- Azure Search integrated vectorization is preferred when available. App-side embedding generation is only a fallback if integrated vectorization is blocked.
- The Azure ingestion command performs a full dev rebuild by creating or updating the index schema, clearing or recreating index content, and uploading documents in batches.
- The RAG API response includes `answer`, `citations`, and `project_ids`.
- Both the modern API route and the temporary compatibility route call the same RAG service behavior.
- Answer generation remains simple and local for this milestone, but it stays behind a generator boundary.
- Confidentiality status is ignored for this remediation phase until the project owner gives new direction.
- Configuration should avoid names that imply confidentiality enforcement is active.
- Logging should record counts, backend choices, and failures, but not raw Content Chunk text, prompts, retrieved snippets, or generated answers.

## Testing Decisions

- Tests should verify external behavior at the highest practical seam before testing lower-level helpers.
- The primary test seam is the RAG service API through HTTP routes.
- The Content Chunk seam is tested directly because stable chunk identity and metadata are core indexing behavior.
- The Azure adapter seam is tested with fake clients so Azure indexing, batching, and result mapping can be verified offline.
- Project Rollup is tested as observable response behavior and as a small result-level behavior where useful.
- Add tests for non-empty message validation and backward-compatible response shape.
- Add tests that both the modern API route and compatibility route return the same response contract.
- Add tests for stable Content Chunk IDs across repeated builds from unchanged content.
- Add tests for chunk metadata needed by Azure indexing and Project Rollup.
- Add tests that text blocks, image captions, and video captions are included as text chunks.
- Add tests that direct image embeddings, OCR, and Vision retrieval are not required for the milestone.
- Add tests for ordered project ID deduplication preserving retrieval rank.
- Add tests for Azure Search document shape using fake indexed chunks.
- Add tests for Azure upload batching using a fake index client.
- Add tests for Azure retrieval result mapping into shared citation objects.
- Add tests that the local backend is selected by `RAG_BACKEND=local`.
- Add tests that `RAG_BACKEND=chroma` is unsupported unless a Chroma adapter is actually implemented.
- Add tests that logging does not write raw prompts, chunk text, retrieved snippets, or generated answers.
- Add an optional real Azure Search smoke test that is skipped unless the required Azure environment variables are present.
- Existing backend tests provide prior art for isolated Flask app fixtures, temporary SQLite databases, and in-process HTTP clients.

## Out of Scope

- Restoring the legacy project-summary source model.
- Restoring Chroma retrieval.
- Restoring Ollama answer generation as a required local backend.
- Enforcing confidentiality filtering or ACLs during this remediation phase.
- Production Azure networking, private endpoints, RBAC hardening, or cost automation.
- Azure OpenAI or Foundry chat answer generation.
- Direct image embeddings, OCR, Vision-based retrieval, or multimodal search.
- Frontend citation rendering beyond preserving the response fields needed for a later UI update.
- Fixing unrelated deployment-script or manifest test failures, except to keep them documented as separate work.

## Further Notes

This spec intentionally supersedes parts of the older RAG specification for the current remediation milestone. The older document remains useful for long-term Azure, security, and cost guardrails, but this milestone is narrower: make indexing and retrieval work against the current content database first.

Before any protected deployment, the temporary confidentiality decision must be revisited. At that point the RAG Prototype should add confidentiality metadata, query-time filtering, and tests that fail closed when filtering cannot be applied.
