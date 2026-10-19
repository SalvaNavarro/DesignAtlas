# Temporarily ignore RAG confidentiality

For the current RAG remediation phase, confidentiality status is intentionally ignored until the project owner says otherwise. This overrides the confidentiality requirements in `specs/RAG.md` for now, so implementation and tests should not block on confidential-project filtering during the Azure indexing and retrieval milestone.

## Consequences

The eventual production/security phase must revisit this decision before any protected deployment. Until then, use neutral config names that do not imply confidentiality enforcement is present.
