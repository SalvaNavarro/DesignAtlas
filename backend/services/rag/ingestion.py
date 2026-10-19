"""RAG ingestion helpers."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
import json
import time
from azure.search.documents.indexes.models import SearchIndex

from flask import current_app

from backend.services.rag.azure_clients import build_index_admin_client, build_search_client
from backend.services.rag.chunking import build_rag_chunks
from backend.services.rag.environment import assert_index_writer
from backend.services.rag.projection import INDEX_DOCUMENT_FIELDS, chunk_to_index_document
from backend.services.rag.azure_policy import assert_azure_ready, assert_text_profile, resource_log, receipt_path

DEFAULT_UPLOAD_BATCH_SIZE = 1000
class RagIngestionError(RuntimeError):
    """A rebuild failed or its documents did not become searchable."""


def build_index_documents() -> list[dict]:
    """Build Azure AI Search document payloads from Azure RAG chunks."""

    return [chunk_to_index_document(chunk) for chunk in build_rag_chunks()]


def build_index_schema(index_name: str | None = None) -> dict:
    """Return the task/content-oriented Azure Search schema description."""

    assert_text_profile()
    schema = {
        "name": index_name or current_app.config["AZURE_SEARCH_INDEX"],
        "fields": [_field_schema(field_name) for field_name in INDEX_DOCUMENT_FIELDS],
    }
    return schema


def rebuild_azure_search_index(
    *,
    index_admin_client=None,
    search_client=None,
    documents: Sequence[dict] | None = None,
    batch_size: int = DEFAULT_UPLOAD_BATCH_SIZE,
) -> dict:
    """Rebuild the production-owned Azure Search index using injectable clients."""

    assert_index_writer()
    receipt = assert_azure_ready()
    if not 1 <= batch_size <= DEFAULT_UPLOAD_BATCH_SIZE:
        raise ValueError("batch_size must be between 1 and 1000")
    upload_documents = list(documents if documents is not None else build_index_documents())
    ids = {item["id"] for item in upload_documents}
    if len(ids) != len(upload_documents):
        raise RagIngestionError("Duplicate document IDs in rebuild input.")
    # Reserve headroom; Azure storage metrics, not payload size, remain authoritative.
    size = len(json.dumps(upload_documents).encode("utf-8"))
    if size + receipt["resource"]["storage_bytes"] > 45 * 1024 * 1024:
        raise RagIngestionError("Sample payload exceeds the conservative Free storage budget.")
    index_name = current_app.config["AZURE_SEARCH_INDEX"]
    index_admin_client = index_admin_client or build_index_admin_client()
    search_client = search_client or build_search_client()
    lock_path = receipt_path().with_name("rebuild.lock")
    try:
        lock = lock_path.open("x")
    except FileExistsError:
        raise RagIngestionError("A rebuild lock exists. Resolve the prior operator session before retrying.") from None
    current_app.logger.info("RAG Azure rebuild started index=%s documents=%s batch_size=%s", index_name, len(ids), batch_size)
    deleted_count = 0
    uploaded_batches = 0
    try:
        _record_index_state("rebuilding")
        index_admin_client.create_or_update_index(SearchIndex(build_index_schema(index_name)))
        deleted_count = _delete_existing_documents(search_client, batch_size=batch_size)
        for batch in _batches(upload_documents, batch_size):
            _require_success(search_client.upload_documents(documents=batch), batch)
            uploaded_batches += 1
        _wait_for_ids(search_client, ids)
        _record_index_state("ready")
    except Exception as exc:
        _record_index_state("failed", error_type=type(exc).__name__)
        current_app.logger.warning("RAG Azure rebuild failed index=%s error_type=%s", index_name, type(exc).__name__)
        raise RagIngestionError("Azure rebuild failed; keep queries/editing paused and rerun after resolving the error.") from None
    finally:
        lock.close()
        lock_path.unlink(missing_ok=True)
    current_app.logger.info("RAG Azure rebuild completed index=%s documents=%s deleted=%s failures=0", index_name, len(ids), deleted_count)
    return {"index_name": index_name, "documents_uploaded": len(ids), "batches_uploaded": uploaded_batches,
            "documents_deleted": deleted_count, "failures": 0}


def _record_index_state(status: str, **facts) -> None:
    state = {"status": status, "index": current_app.config["AZURE_SEARCH_INDEX"],
             "endpoint": current_app.config["AZURE_SEARCH_ENDPOINT"].rstrip("/")}
    path = receipt_path().with_name("index_state.json")
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state), encoding="utf-8")
    temporary.replace(path)
    resource_log("rebuild", status, index=state["index"], **facts)


def _require_success(results, documents) -> None:
    results = list(results or [])
    expected = {item["id"] for item in documents}
    if (len(results) != len(documents) or {getattr(item, "key", None) for item in results} != expected
            or any(getattr(item, "succeeded", False) is not True for item in results)):
        raise RagIngestionError("Azure did not acknowledge every document operation.")


def _wait_for_ids(client, expected: set[str]) -> None:
    for _ in range(20):
        actual = {item["id"] for item in client.search(search_text="*", select=["id"])}
        if actual == expected:
            return
        time.sleep(0.5)
    raise RagIngestionError("The rebuilt index did not become searchable within the readiness window.")


def _field_schema(field_name: str) -> dict:
    schemas = {
        "id": {"name": "id", "type": "Edm.String", "key": True},
        "project_id": {"name": "project_id", "type": "Edm.String", "filterable": True},
        "task_no": {"name": "task_no", "type": "Edm.Int32", "filterable": True, "sortable": True},
        "project_name": {
            "name": "project_name",
            "type": "Edm.String",
            "searchable": True,
            "filterable": True,
        },
        "task_name": {
            "name": "task_name",
            "type": "Edm.String",
            "searchable": True,
            "filterable": True,
        },
        "category_id": {"name": "category_id", "type": "Edm.Int32", "filterable": True},
        "content_type": {"name": "content_type", "type": "Edm.String", "filterable": True},
        "chunk_text": {"name": "chunk_text", "type": "Edm.String", "searchable": True},
        "source_uri": {"name": "source_uri", "type": "Edm.String", "retrievable": True},
        "asset_uri": {"name": "asset_uri", "type": "Edm.String", "retrievable": True},
        "updated_at": {
            "name": "updated_at",
            "type": "Edm.DateTimeOffset",
            "filterable": True,
            "sortable": True,
        },
    }
    return schemas[field_name]


def _delete_existing_documents(search_client, *, batch_size: int) -> int:
    # Enumerate the old IDs once so eventual consistency cannot cause an endless delete loop.
    old_ids = list(dict.fromkeys(item["id"] for item in search_client.search(search_text="*", select=["id"])))
    for batch in _batches([{"id": key} for key in old_ids], batch_size):
        _require_success(search_client.delete_documents(documents=batch), batch)
    _wait_for_ids(search_client, set())
    return len(old_ids)


def _batches(documents: Sequence[dict], batch_size: int) -> Iterable[list[dict]]:
    if batch_size <= 0:
        raise ValueError("batch_size must be positive.")

    for start in range(0, len(documents), batch_size):
        yield list(documents[start : start + batch_size])


def upload_to_azure_search() -> dict:
    """Run the guarded Azure Search rebuild path."""

    return rebuild_azure_search_index()
