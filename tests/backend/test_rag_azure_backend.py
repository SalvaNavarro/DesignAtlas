"""Tests for Azure RAG backend wiring without network access."""

import pytest

from backend.services.rag.azure_policy import AzurePolicyError
from backend.services.rag import azure_clients
from backend.services.rag.ingestion import rebuild_azure_search_index
from backend.services.rag.retrievers import AzureSearchRagRetriever, build_retriever


pytestmark = pytest.mark.usefixtures("azure_ready")

def test_build_retriever_selects_local_without_azure_config(app):
    """Keyword Retrieval should not require Azure settings or credentials."""

    app.config["RAG_BACKEND"] = "local"
    app.config["AZURE_SEARCH_ENDPOINT"] = ""

    with app.app_context():
        retriever = build_retriever()

    assert retriever.__class__.__name__ == "LocalRagRetriever"


def test_build_retriever_selects_configured_azure_search(monkeypatch, app):
    """Azure backend selection should construct the configured search client."""

    fake_client = object()
    monkeypatch.setattr("backend.services.rag.retrievers.build_search_client", lambda: fake_client)
    app.config["RAG_BACKEND"] = "azure_search"

    with app.app_context():
        retriever = build_retriever()

    assert isinstance(retriever, AzureSearchRagRetriever)
    assert retriever.search_client is fake_client


def test_azure_backend_requires_explicit_search_config(app):
    """Missing Azure Search configuration should fail clearly."""

    app.config.update(
        RAG_BACKEND="azure_search",
        AZURE_SEARCH_ENDPOINT="",
        AZURE_SEARCH_INDEX="atlas-project-rag-test",
        AZURE_ALLOWED_GEOGRAPHY="uksouth",
        AZURE_AUTH_MODE="api_key",
        AZURE_SEARCH_API_KEY="secret",
    )

    with app.app_context(), pytest.raises(AzurePolicyError) as error:
        build_retriever()

    assert "AZURE_SEARCH_ENDPOINT is required" in str(error.value)


def test_api_route_returns_contract_for_azure_backend(monkeypatch, app, client):
    """The API should use the selected Azure backend and return the shared shape."""

    fake_client = FakeSearchClient(
        [
            {
                "id": "0888_0_1_text_0_0000",
                "project_id": "0888",
                "task_no": 0,
                "project_name": "Design Atlas",
                "task_name": "Habitat",
                "content_type": "text",
                "chunk_text": "Retrieved Azure snippet",
                "source_uri": "/tasks/0888/0",
                "@search.score": 12.5,
            }
        ]
    )
    monkeypatch.setattr("backend.services.rag.retrievers.build_search_client", lambda: fake_client)
    app.config["RAG_BACKEND"] = "azure_search"

    api_response = client.post("/api/rag", json={"message": "habitat"})

    assert api_response.status_code == 200
    assert api_response.get_json() == {
        "answer": "Design Atlas / Habitat: Retrieved Azure snippet",
        "generation": {"status": "excerpts", "reason": "generation_disabled", "citation_numbers": []},
        "citations": [
            {
                "project_id": "0888",
                "task_no": 0,
                "project_name": "Design Atlas",
                "task_name": "Habitat",
                "chunk_id": "0888_0_1_text_0_0000",
                "content_type": "text",
                "snippet": "Retrieved Azure snippet",
                "source_uri": "/tasks/0888/0",
                "score": 12.5,
                "source": "azure_search",
            }
        ],
        "project_ids": ["0888"],
        "retrieval": {
            "backend": "mixed",
            "fallback": False,
            "reason": None,
            "status": "complete", "azure": "success", "keyword": "success",
        },
    }


def test_build_search_client_uses_api_key_credential_factory(app, azure_ready):
    """Client construction should be testable without importing Azure SDK clients."""

    app.config.update(
        AZURE_SEARCH_ENDPOINT="https://demo.search.windows.net",
        AZURE_SEARCH_INDEX="atlas-index",
        AZURE_ALLOWED_GEOGRAPHY="uksouth",
        AZURE_AUTH_MODE="api_key",
        AZURE_SEARCH_API_KEY="secret",
    )

    azure_ready()
    with app.app_context():
        client = azure_clients.build_search_client(
            search_client_cls=FakeConstructedSearchClient,
            credential_factory=lambda: "credential",
        )

    assert client.kwargs == {
        "endpoint": "https://demo.search.windows.net",
        "index_name": "atlas-index",
        "credential": "credential",
        "connection_timeout": 5, "read_timeout": 10, "retry_total": 1,
    }


def test_rebuild_constructs_real_clients_when_not_injected(monkeypatch, app, azure_ready):
    """The ingestion path should use configured Azure clients by default."""

    admin_client = FakeIndexAdminClient()
    search_client = FakeSearchClient([])
    monkeypatch.setattr("backend.services.rag.ingestion.build_index_admin_client", lambda: admin_client)
    monkeypatch.setattr("backend.services.rag.ingestion.build_search_client", lambda: search_client)
    monkeypatch.setattr("backend.services.rag.ingestion.build_index_documents", lambda: [])
    app.config["AZURE_SEARCH_INDEX"] = "atlas-project-rag-test"
    azure_ready()

    with app.app_context():
        result = rebuild_azure_search_index()

    assert admin_client.created_or_updated_indexes == ["atlas-project-rag-test"]
    assert result["documents_uploaded"] == 0


class FakeConstructedSearchClient:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


class FakeIndexAdminClient:
    def __init__(self):
        self.created_or_updated_indexes: list[str] = []

    def create_or_update_index(self, index: dict):
        self.created_or_updated_indexes.append(index["name"])


from rag_support import SearchDocuments


class FakeSearchClient(SearchDocuments):
    def __init__(self, results):
        super().__init__(results=results)
