"""Regression tests for RAG review findings."""

import pytest


from backend.services.rag.ingestion import build_index_schema, rebuild_azure_search_index
from backend.services.rag.retrievers import AzureSearchRagRetriever


pytestmark = pytest.mark.usefixtures("azure_ready")

def test_index_schema_rejects_model_configuration(app):
    from backend.services.rag.azure_policy import AzurePolicyError
    app.config["AZURE_OPENAI_EMBEDDING_DEPLOYMENT"] = "paid-model"
    with pytest.raises(AzurePolicyError):
        build_index_schema()


def test_azure_retriever_rejects_model_before_query(app):
    from backend.services.rag.azure_policy import AzurePolicyError
    client = CapturingSearchClient([])
    app.config["AZURE_OPENAI_EMBEDDING_DEPLOYMENT"] = "paid-model"
    with pytest.raises(AzurePolicyError):
        AzureSearchRagRetriever(search_client=client).search("question")
    assert client.calls == []


def test_rebuild_deletes_all_existing_documents_across_pages(app, azure_ready):
    app.config["AZURE_SEARCH_INDEX"] = "atlas-rag-test"
    azure_ready()
    search_client = PagingDeleteSearchClient([f"old-{index}" for index in range(1005)])

    with app.app_context():
        result = rebuild_azure_search_index(
            index_admin_client=FakeIndexAdminClient(),
            search_client=search_client,
            documents=[],
            batch_size=1000,
        )

    assert result["documents_deleted"] == 1005
    assert [len(batch) for batch in search_client.deleted_batches] == [1000, 5]
    assert search_client.deleted_batches[0][0] == {"id": "old-0"}
    assert search_client.deleted_batches[1][-1] == {"id": "old-1004"}


def test_rag_rejects_non_string_message(client):
    response = client.post("/api/rag", json={"message": {"raw": "object"}})

    assert response.status_code == 400
    assert response.get_json() == {
        "error": "validation_error",
        "message": "A non-empty string message is required.",
    }


class CapturingSearchClient:
    def __init__(self, results: list[dict]):
        self.results = results
        self.calls: list[dict] = []

    def search(self, *, search_text: str, top: int, select: list[str], **kwargs):
        self.calls.append(
            {
                "search_text": search_text,
                "top": top,
                "select": select,
                **kwargs,
            }
        )
        return self.results


class FakeIndexAdminClient:
    def create_or_update_index(self, index: dict):
        return None


from rag_support import SearchDocuments


class PagingDeleteSearchClient(SearchDocuments):
    pass
