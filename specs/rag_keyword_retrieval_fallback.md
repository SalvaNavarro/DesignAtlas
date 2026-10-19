# RAG Keyword Retrieval Fallback

Triage label: `ready-for-agent`

## Problem Statement

The RAG Prototype can use Azure AI Search for retrieval, but when Azure is unavailable the server-side experience currently fails instead of returning useful results from Design Atlas's own Production Task content. This is especially painful on development and production servers because a temporary Azure outage, configuration issue, quota condition, or network problem can make the Knowledge Base unusable even though the application database still contains searchable content.

The user wants Azure AI Search to remain the primary retrieval path, but wants a server-side Keyword Retrieval Fallback that works in development and production. The fallback should be explicit, configurable, observable in the API response, and named without implying it is local-only or confidentiality-aware.

## Solution

Add a Keyword Retrieval Fallback mode to the RAG Prototype. When the primary Azure retrieval path is selected and becomes technically unavailable, the RAG service should fall back to Keyword Retrieval and return results from non-deleted Production Tasks. This fallback should be enabled with `RAG_SEARCH_FALLBACK_MODE=keyword_on_unavailable` and disabled with `RAG_SEARCH_FALLBACK_MODE=disabled`.

Keyword Retrieval Fallback should trigger only for technical Azure unavailability. It should not trigger for normal empty Azure results, invalid user input, or other successful no-match outcomes. The API response should include retrieval metadata showing whether the primary backend or fallback backend produced the response.

Keyword Retrieval intentionally searches all non-deleted Production Tasks for this slice. The `enable_rag` flag remains a precautionary gate for Azure AI Search participation only, until data privacy and access-control behavior is revisited.

## User Stories

1. As a Design Atlas user, I want the Knowledge Base to keep returning useful results when Azure AI Search is unavailable, so that temporary Azure problems do not make the feature unusable.
2. As a Design Atlas user, I want fallback results to come from Design Atlas Production Task content, so that the answer is still grounded in internal application data.
3. As a Design Atlas user, I want normal empty Azure results to stay empty, so that fallback does not pretend there are matches when Azure successfully found none.
4. As a Design Atlas user, I want invalid questions or malformed requests to return normal validation errors, so that bad input is not hidden by fallback behavior.
5. As a Design Atlas maintainer, I want Azure AI Search to remain the primary retrieval path, so that the RAG Prototype can keep using Azure retrieval when it is available.
6. As a Design Atlas maintainer, I want Keyword Retrieval Fallback to be enabled by configuration, so that deployment environments can choose the desired behavior explicitly.
7. As a Design Atlas maintainer, I want the fallback configuration name to avoid local-only wording, so that the same behavior is clear on development and production servers.
8. As a Design Atlas maintainer, I want fallback responses to include retrieval metadata, so that support and debugging can tell whether Azure or Keyword Retrieval served a request.
9. As a Design Atlas maintainer, I want technical Azure outages to map to Keyword Retrieval Fallback, so that temporary service failure becomes a degraded-but-working mode.
10. As a Design Atlas maintainer, I want Azure authentication or configuration unavailability to map to Keyword Retrieval Fallback, so that deployment mistakes can be diagnosed from metadata instead of becoming a hard user-facing failure.
11. As a Design Atlas maintainer, I want Azure throttling and server-side Azure failures to map to Keyword Retrieval Fallback, so that capacity or transient platform issues do not block all searching.
12. As a Design Atlas maintainer, I want successful Azure zero-result responses to remain successful zero-result responses, so that Keyword Retrieval Fallback does not change search semantics unnecessarily.
13. As a Design Atlas maintainer, I want Keyword Retrieval to search all non-deleted Production Tasks, so that fallback behaves like broad internal application search rather than only Azure-opted-in RAG content.
14. As a Design Atlas maintainer, I want the `enable_rag` flag to continue gating Azure AI Search participation, so that Azure indexing remains cautious until privacy behavior is fully sorted.
15. As a Design Atlas maintainer, I want deleted Production Tasks excluded from Keyword Retrieval, so that removed content does not reappear through the Knowledge Base.
16. As a Design Atlas maintainer, I want the fallback to keep using Content Chunk-style citations where practical, so that Project Rollup and citation display can continue working.
17. As a Design Atlas maintainer, I want the fallback path to reuse the existing answer-generation boundary, so that retrieval degradation does not require a separate answer pipeline.
18. As a Design Atlas maintainer, I want the API error behavior to remain clear when both Azure and Keyword Retrieval are unavailable, so that hard failures are still visible.
19. As a Design Atlas maintainer, I want logs to record backend choice and fallback reason without raw prompts or content, so that operational diagnosis does not leak retrieved text into logs.
20. As a future security reviewer, I want this fallback to be documented as broader than Azure RAG scope, so that it is not mistaken for the final privacy or access-control model.
21. As a future RAG implementer, I want the terms Keyword Retrieval and Keyword Retrieval Fallback used consistently, so that code, specs, and support conversations do not drift back to local-only wording.
22. As a future RAG implementer, I want fallback behavior to be tested with fake Azure failures, so that the behavior is stable without relying on live Azure outages.
23. As a future RAG implementer, I want Azure-specific retriever behavior to stay separately testable, so that fallback does not blur primary retrieval behavior.
24. As a future RAG implementer, I want response metadata to make fallback observable to frontend code, so that the UI can later show degraded-mode messaging if desired.
25. As a future RAG implementer, I want confidentiality and user-level filtering called out as out of scope, so that this slice does not accidentally claim stronger security guarantees than it provides.

## Implementation Decisions

- Use the domain terms **Keyword Retrieval** and **Keyword Retrieval Fallback** consistently.
- Add `RAG_SEARCH_FALLBACK_MODE` as the fallback configuration variable.
- Support at least two fallback mode values: `disabled` and `keyword_on_unavailable`.
- Configure development and production server environments with `RAG_SEARCH_FALLBACK_MODE=keyword_on_unavailable` from day one.
- Azure AI Search remains the primary retrieval path when the RAG backend is configured for Azure retrieval.
- Keyword Retrieval Fallback is attempted only after the Azure retrieval path is selected and fails with a technical availability error.
- Keyword Retrieval Fallback is not attempted for normal empty Azure results.
- Keyword Retrieval Fallback is not attempted for invalid user input or request validation failures.
- Technical availability errors include timeout, connection failure, Azure client construction/configuration failure, authentication failure, Azure service unavailable responses, Azure throttling responses, and Azure server errors.
- If both Azure retrieval and Keyword Retrieval Fallback fail, the API should still return a clear unavailable error rather than hiding the failure.
- Keyword Retrieval searches all non-deleted Production Tasks.
- Keyword Retrieval does not require `enable_rag=true` for this slice.
- The `enable_rag` flag remains the gate for Azure AI Search indexing and Azure retrieval participation.
- Deleted Production Tasks remain excluded from Keyword Retrieval.
- The RAG API response includes retrieval metadata describing the backend that served the response, whether fallback was used, and the fallback reason when relevant.
- The retrieval metadata uses stable values that clients can inspect, such as backend `azure_search` or `keyword`, fallback `true` or `false`, and reason `azure_unavailable` when the fallback path is used.
- Existing answer generation and Project Rollup behavior should continue to receive citations from whichever retrieval path served the request.
- Logging should record backend choice, fallback mode, fallback use, and technical failure category, but should not log raw questions, Content Chunk text, retrieved snippets, or generated answers.
- The current temporary decision to ignore confidentiality still applies, and this feature should not introduce names or behavior that imply confidentiality enforcement exists.
- This decision is significant enough to record in an ADR because Keyword Retrieval Fallback intentionally uses broader Production Task scope than Azure RAG while privacy work remains incomplete.

## Testing Decisions

- Tests should assert observable behavior at the highest practical seam rather than private implementation details.
- The primary test seam is the RAG API/service boundary: submit a normal RAG question, simulate Azure unavailability, and assert that the response succeeds through Keyword Retrieval Fallback with retrieval metadata.
- Service-level tests should verify that successful empty Azure results do not trigger Keyword Retrieval Fallback.
- Service-level tests should verify that validation failures do not trigger Keyword Retrieval Fallback.
- Service-level tests should verify the configured fallback mode: `disabled` preserves the unavailable error, while `keyword_on_unavailable` uses Keyword Retrieval for technical Azure failure.
- Retriever-level tests should verify that Keyword Retrieval includes non-deleted Production Tasks regardless of `enable_rag`.
- Retriever-level tests should verify that Keyword Retrieval excludes deleted Production Tasks.
- Existing Content Chunk tests should continue to protect Azure RAG chunking behavior where `enable_rag=true` is required.
- Azure adapter tests should use fake clients or fake exceptions to cover timeout, connection, authentication/configuration, throttling, and server-error categories without depending on live Azure availability.
- API tests should verify retrieval metadata for primary Azure success, Keyword Retrieval Fallback success, and hard unavailable failure.
- Logging tests should verify that fallback metadata can be logged without raw prompt or content leakage.
- Prior art exists in the current RAG API tests, RAG config tests, RAG chunking tests, Azure retrieval tests, and logging tests.

## Out of Scope

- Implementing final confidentiality filtering or user-level access control.
- Preventing leakage to an authorized app user who can reach the Knowledge Base but should not see particular Production Tasks.
- Changing the current temporary ADR that ignores RAG confidentiality.
- Changing the Azure Search index schema except where metadata is needed to preserve existing behavior.
- Using Keyword Retrieval as a second-pass recall booster after successful Azure retrieval.
- Falling back on normal zero-result Azure responses.
- Frontend degraded-mode messaging beyond preserving API metadata for future use.
- Adding Chroma, Ollama, or a separate vector database.
- Implementing Azure OpenAI answer generation or Foundry-specific orchestration.
- Direct image embeddings, OCR, Vision-based retrieval, or multimodal search.

## Further Notes

This spec intentionally treats Keyword Retrieval Fallback as a degraded server-side retrieval path, not as the final privacy model. It is broader than Azure RAG because it searches all non-deleted Production Tasks while `enable_rag` remains an Azure-only precaution.

Because that scope difference is deliberate and potentially surprising, an ADR should capture the tradeoff before or alongside implementation.