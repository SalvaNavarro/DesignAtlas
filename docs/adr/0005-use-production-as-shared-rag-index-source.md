# Use production as the sole source for the shared RAG index

Azure AI Search indexes every eligible RAG-enabled task from the production server database. Only production writes to the shared index; local development and the development server consume it for retrieval. This keeps indexed content authoritative while avoiding independent databases reconciling and deleting each other's indexed documents.

## Consequences

RAG Tester is a production-authored test task copied explicitly into local development and the development server through Makefile commands and supporting scripts. Copies preserve citation identity and required content/media. Refreshing a previously imported copy replaces local edits, leaves unrelated tasks untouched, and stops on unrelated identity collisions.

Local development and the development server restrict Azure retrieval to the copied task through environment configuration; production queries all eligible indexed content. Keyword Retrieval searches all non-deleted Production Tasks in the current environment, regardless of Azure participation, so site-wide searches continue to return content outside RAG Tester. Keyword Retrieval does not require an imported tester, but pauses while a tester import or recovery lock is present. This revises the original decision to restrict both retrieval paths to RAG Tester, which prevented existing site content from appearing in keyword results. Makefile commands sync-rag-tester-local and sync-rag-tester-dev use the existing PowerShell remoting approach to read the production task and refresh the destination copy, including media and thumbnail.

Indexing runs automatically through the existing synchronization worker on the production server. Only that worker receives Azure write credentials; local development and the development server use query-only credentials.

Copies refresh manually after production edits. Temporary differences between the indexed production content and destination copies are accepted; testing waits for a refresh and production indexing to catch up. If the source task is missing, deleted, or RAG-disabled, the copy command stops with a clear explanation and leaves the destination unchanged.

The production project ID and task number are configured once after RAG Tester is created. Copying and development retrieval use that identity rather than matching task names.

The intended initial cutover verifies the production database/index configuration, eliminates other writers, and reconciles the shared index against eligible production content, removing prior local-only content. Execution remains separate from this design discussion.

All automatic indexing runs once nightly and processes only pending task refresh markers using the existing single-pass worker without full reconciliation. Published changes may wait until the next nightly run; failed work remains pending for retry. Full reconciliation is reserved for the initial production cutover and explicit manual recovery, avoiding repeated uploads of unchanged content. The scheduling code must include a comment stating that greater frequency may be needed in future and requires explicit user approval before changing it. Indexing remains text-only under the existing Free-tier restriction.
