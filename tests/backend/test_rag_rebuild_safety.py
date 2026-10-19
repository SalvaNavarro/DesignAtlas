"""Rebuild failure and readiness checks at the ingestion interface."""
from types import SimpleNamespace

import pytest
from backend.services.rag.ingestion import rebuild_azure_search_index


class IndexAdmin:
    def create_or_update_index(self, index):
        pass


class Documents:
    def __init__(self, fail_delete=False, fail_upload=False):
        self.ids = {"old"}
        self.fail_delete = fail_delete
        self.fail_upload = fail_upload

    def search(self, *, search_text, select, top=None):
        return [{"id": key} for key in sorted(self.ids)][:top]

    def delete_documents(self, documents):
        if not self.fail_delete:
            self.ids.difference_update(item["id"] for item in documents)
        return [SimpleNamespace(key=item["id"], succeeded=not self.fail_delete) for item in documents]

    def upload_documents(self, documents):
        if not self.fail_upload:
            self.ids.update(item["id"] for item in documents)
        return [SimpleNamespace(key=item["id"], succeeded=not self.fail_upload) for item in documents]


@pytest.mark.parametrize("operation", ["delete", "upload"])
def test_partial_failure_is_not_reported_as_a_successful_rebuild(app, azure_ready, operation):
    from backend.services.rag.ingestion import RagIngestionError
    client = Documents(fail_delete=operation == "delete", fail_upload=operation == "upload")
    with pytest.raises(RagIngestionError):
        rebuild_azure_search_index(index_admin_client=IndexAdmin(), search_client=client, documents=[{"id": "new"}])


def test_rebuild_verifies_searchable_ids_and_returns_success_counts(app, azure_ready):
    client = Documents()
    result = rebuild_azure_search_index(index_admin_client=IndexAdmin(), search_client=client, documents=[{"id": "new"}])
    assert result["documents_uploaded"] == 1
    assert result["documents_deleted"] == 1
    assert client.ids == {"new"}
