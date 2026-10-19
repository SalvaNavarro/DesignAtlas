# Use migrated content model for RAG

The RAG prototype will index the current migrated content model (`Project`, `Task`, `Block`, `Text`, `Image`, and `Video`) instead of restoring the legacy `Project.summary` source described in `specs/RAG.md`. This keeps RAG aligned with the current database and publishing workflow, while preserving project-level UI behavior through project rollup from task/content citations.

## Considered Options

- Restore or reintroduce `Project.summary` and implement the spec literally.
- Index the migrated content model and update the implementation plan to match the current application.

## Consequences

Chunk IDs and Azure Search schema should be task/content-oriented, not summary-oriented. Existing image and video captions may be indexed as text chunks, but direct image embeddings, OCR, and Vision-based retrieval remain out of scope for the first Azure retrieval milestone.
