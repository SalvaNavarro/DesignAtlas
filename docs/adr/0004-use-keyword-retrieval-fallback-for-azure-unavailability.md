# Use Keyword Retrieval Fallback for Azure unavailability

The RAG Prototype will use Keyword Retrieval Fallback when Azure AI Search is selected but technically unavailable. Keyword Retrieval intentionally searches all non-deleted Production Tasks, while `enable_rag` remains an Azure AI Search participation gate only; this keeps the Knowledge Base degraded-but-working on development and production servers before final privacy and user-level filtering are designed.

## Consequences

Keyword Retrieval Fallback is broader than Azure RAG scope for now, so future security work must not treat this as the final confidentiality or access-control model. Responses and logs should make fallback use observable without recording raw prompts, Content Chunk text, snippets, or generated answers.