"""Explicitly opt-in, read-only live test of the already rebuilt demo index.

Never creates resources or modifies documents. Preflight is mandatory and expires.
"""
import os

import pytest

from backend import create_app

_REQUIRED = ("AZURE_SEARCH_ENDPOINT", "AZURE_SEARCH_API_KEY", "AZURE_SEARCH_SMOKE_QUERY", "AZURE_SEARCH_SMOKE_CHUNK_ID")
pytestmark = pytest.mark.skipif(
    os.environ.get("RAG_RUN_AZURE_SMOKE", "").lower() != "true"
    or os.environ.get("RAG_AZURE_ENABLED", "").lower() != "true"
    or any(not os.environ.get(name) for name in _REQUIRED),
    reason="Live Azure smoke requires explicit enablement, a query key, preflight, and a known indexed sample.",
)


def test_azure_search_smoke_retrieves_known_demo_content_through_api():
    app = create_app()
    app.config.update(RAG_BACKEND="azure_search", RAG_AZURE_ENABLED=True)
    with app.app_context():
        from backend.services.rag.azure_policy import assert_azure_ready
        assert_azure_ready(for_query=True)
    response = app.test_client().post("/api/rag", json={"message": os.environ["AZURE_SEARCH_SMOKE_QUERY"]})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["retrieval"]["azure"] == "success"
    assert payload["retrieval"]["fallback"] is False
    assert any(c["chunk_id"] == os.environ["AZURE_SEARCH_SMOKE_CHUNK_ID"] and c["source"] == "azure_search"
               for c in payload["citations"])
    assert payload["project_ids"] == list(dict.fromkeys(c["project_id"] for c in payload["citations"]))
