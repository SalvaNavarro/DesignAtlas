"""Synchronize committed Production Tasks into Azure Search."""
import json
import time

from flask import current_app
from sqlalchemy import select, update

from backend.extensions import db
from backend.models import RagRefreshMarker, Task
from backend.services.rag.azure_clients import build_search_client
from backend.services.rag.azure_policy import assert_azure_ready, receipt_path
from backend.services.rag.chunking import build_generation_chunks
from backend.services.rag.ingestion import RagIngestionError, _batches, _require_success
from backend.services.rag.refresh_markers import mark_rag_refresh_needed
from backend.services.rag.environment import assert_index_writer
from backend.services.rag.projection import INDEX_DOCUMENT_FIELDS, chunk_to_index_document


def synchronize_pending_tasks(*, search_client=None, reconcile=False, readiness_attempts=20) -> dict:
    """Consume durable publication markers; call from a dedicated worker process."""
    assert_index_writer()
    if readiness_attempts < 1:
        raise ValueError("readiness_attempts must be positive")
    if not reconcile and db.session.scalar(select(RagRefreshMarker.project_id).where(
        RagRefreshMarker.status == "needed").limit(1)) is None:
        return {"synchronized": 0, "failed": 0}
    receipt = assert_azure_ready(for_query=True)
    lock_path = receipt_path().with_name("rebuild.lock")
    try:
        lock = lock_path.open("x")
    except FileExistsError:
        raise RagIngestionError("An index writer lock exists; retry after the current writer finishes.") from None
    client = search_client
    try:
        if client is None:
            client = build_search_client()
        return _synchronize_pending_tasks(
            search_client=client, reconcile=reconcile, readiness_attempts=readiness_attempts,
            storage_bytes=receipt["resource"]["storage_bytes"],
        )
    finally:
        try:
            if search_client is None and client is not None:
                client.close()
        finally:
            lock.close()
            lock_path.unlink(missing_ok=True)


def _synchronize_pending_tasks(*, search_client, reconcile, readiness_attempts, storage_bytes):
    client = search_client
    if reconcile:
        indexed = list(client.search(search_text="*", select=["id", "project_id", "task_no"]))
        tasks = set(db.session.execute(select(Task.project_id, Task.task_no)).all())
        for project_id, task_no in tasks:
            mark_rag_refresh_needed(project_id, task_no)
        db.session.commit()
        orphans = [{"id": d["id"]} for d in indexed if (d["project_id"], d["task_no"]) not in tasks]
        for batch in _batches(orphans, 1000):
            _require_success(client.delete_documents(documents=batch), batch)
    markers = db.session.scalars(select(RagRefreshMarker).where(RagRefreshMarker.status == "needed")).all()
    synchronized = 0
    failed = 0
    for marker in markers:
        try:
            project_id, task_no, marked_at = marker.project_id, marker.task_no, marker.marked_at
            documents = [chunk_to_index_document(chunk) for chunk in
                         build_generation_chunks([(marker.project_id, marker.task_no)])]
            payload_bytes = len(json.dumps(documents).encode("utf-8")) if documents else 0
            if documents and storage_bytes + payload_bytes > 45 * 1024 * 1024:
                raise RagIngestionError("Task payload exceeds the conservative Free storage budget.")
            storage_bytes += payload_bytes
            db.session.commit()  # Release the read transaction before network I/O.
            project = project_id.replace("'", "''")
            task_filter = f"project_id eq '{project}' and task_no eq {task_no}"
            existing = {d["id"] for d in client.search(search_text="*", select=["id"], filter=task_filter)}
            for batch in _batches(documents, 1000):
                _require_success(client.upload_documents(documents=batch), batch)
            obsolete = existing - {d["id"] for d in documents}
            for batch in _batches([{"id": key} for key in obsolete], 1000):
                _require_success(client.delete_documents(documents=batch), batch)
            expected = {d["id"]: d for d in documents}
            for attempt in range(readiness_attempts):
                actual = {d["id"]: {field: d.get(field) for field in INDEX_DOCUMENT_FIELDS} for d in client.search(
                    search_text="*", select=INDEX_DOCUMENT_FIELDS, filter=task_filter)}
                if actual == expected:
                    break
                if attempt + 1 == readiness_attempts:
                    raise RagIngestionError("Task documents did not become searchable; retry synchronization.")
                time.sleep(0.5)
            result = db.session.execute(update(RagRefreshMarker).where(
                RagRefreshMarker.project_id == project_id,
                RagRefreshMarker.task_no == task_no,
                RagRefreshMarker.marked_at == marked_at,
                RagRefreshMarker.status == "needed",
            ).values(status="synchronized").execution_options(synchronize_session=False))
            db.session.commit()
            synchronized += result.rowcount
        except Exception as exc:
            db.session.rollback()
            failed += 1
            current_app.logger.warning("RAG task synchronization failed error_type=%s", type(exc).__name__)
    return {"synchronized": synchronized, "failed": failed}
