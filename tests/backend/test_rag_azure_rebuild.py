"""Tests for Azure Search rebuild orchestration using fake clients."""

import pytest

from backend.services.rag.ingestion import rebuild_azure_search_index


pytestmark = pytest.mark.usefixtures("azure_ready")

def test_rag_azure_rebuild_prepares_schema_clears_and_uploads_batches(app, azure_ready):
    """A dev rebuild should prepare schema, clear stale docs, and upload batches."""

    app.config["AZURE_SEARCH_INDEX"] = "atlas-project-rag-test"
    azure_ready()
    admin_client = FakeIndexAdminClient()
    search_client = FakeSearchClient(existing_document_ids=["old-1", "old-2"])
    documents = [
        _document("new-1"),
        _document("new-2"),
        _document("new-3"),
    ]

    with app.app_context():
        result = rebuild_azure_search_index(
            index_admin_client=admin_client,
            search_client=search_client,
            documents=documents,
            batch_size=2,
        )

    assert admin_client.created_or_updated_indexes == ["atlas-project-rag-test"]
    assert search_client.delete_search_tops == [None, None, None]
    assert search_client.deleted_batches == [[{"id": "old-1"}, {"id": "old-2"}]]
    assert search_client.uploaded_batches == [
        [_document("new-1"), _document("new-2")],
        [_document("new-3")],
    ]
    assert result == {
        "index_name": "atlas-project-rag-test",
        "documents_uploaded": 3,
        "batches_uploaded": 2,
        "documents_deleted": 2,
        "failures": 0,
    }


def test_rag_azure_rebuild_uses_empty_delete_when_index_has_no_documents(app):
    """Clearing an empty prototype index should still allow upload to continue."""

    admin_client = FakeIndexAdminClient()
    search_client = FakeSearchClient(existing_document_ids=[])

    with app.app_context():
        result = rebuild_azure_search_index(
            index_admin_client=admin_client,
            search_client=search_client,
            documents=[_document("new-1")],
            batch_size=100,
        )

    assert search_client.delete_search_tops == [None, None, None]
    assert search_client.deleted_batches == []
    assert search_client.uploaded_batches == [[_document("new-1")]]
    assert result["documents_uploaded"] == 1
    assert result["documents_deleted"] == 0


def _document(document_id: str) -> dict:
    return {
        "id": document_id,
        "project_id": "0888",
        "task_no": 0,
        "project_name": "Design Atlas",
        "task_name": "Task",
        "category_id": 1,
        "content_type": "text",
        "chunk_text": f"Chunk {document_id}",
        "source_uri": "/tasks/0888/0",
        "asset_uri": None,
        "updated_at": None,
    }


class FakeIndexAdminClient:
    def __init__(self):
        self.created_or_updated_indexes: list[str] = []

    def create_or_update_index(self, index: dict):
        self.created_or_updated_indexes.append(index["name"])


from rag_support import SearchDocuments


class FakeSearchClient(SearchDocuments):
    pass
