"""Azure Search client construction for RAG."""

from __future__ import annotations

from flask import current_app
from backend.services.rag.azure_policy import assert_azure_ready, assert_azure_enabled


class AzureSearchConfigurationError(RuntimeError):
    """Raised when Azure Search cannot be configured explicitly."""


def build_search_client(*, search_client_cls=None, credential_factory=None):
    """Build an Azure Search document client from Flask configuration."""

    config = _validated_config()
    if search_client_cls is None:
        from azure.search.documents import SearchClient

        search_client_cls = SearchClient

    credential = (credential_factory or build_azure_search_credential)()
    return search_client_cls(
        endpoint=config["endpoint"],
        index_name=config["index_name"],
        credential=credential,
        connection_timeout=5, read_timeout=10, retry_total=1,
    )


def build_index_admin_client(*, index_client_cls=None, credential_factory=None):
    """Build an Azure Search index administration client from Flask configuration."""

    config = _validated_config()
    if index_client_cls is None:
        from azure.search.documents.indexes import SearchIndexClient

        index_client_cls = SearchIndexClient

    credential = (credential_factory or build_azure_search_credential)()
    return index_client_cls(endpoint=config["endpoint"], credential=credential, connection_timeout=5, read_timeout=10, retry_total=1)


def build_azure_search_credential():
    """Build the configured Azure Search credential."""

    assert_azure_enabled()
    auth_mode = str(current_app.config.get("AZURE_AUTH_MODE", "")).strip().lower()
    if auth_mode == "api_key":
        api_key = str(current_app.config.get("AZURE_SEARCH_API_KEY", "")).strip()
        if not api_key:
            raise AzureSearchConfigurationError(
                "AZURE_SEARCH_API_KEY is required when AZURE_AUTH_MODE=api_key."
            )
        from azure.core.credentials import AzureKeyCredential

        return AzureKeyCredential(api_key)

    if auth_mode == "managed_identity":
        from azure.identity import DefaultAzureCredential

        return DefaultAzureCredential()

    raise AzureSearchConfigurationError(
        "AZURE_AUTH_MODE must be one of: managed_identity, api_key."
    )


def assert_azure_search_configured() -> None:
    """Validate Azure Search configuration without constructing SDK clients."""

    _validated_config()
    build_azure_search_credential()


def _validated_config() -> dict[str, str]:
    assert_azure_ready()
    if current_app.config.get("RAG_DISABLE_RAW_CONTENT_LOGGING") is not True:
        raise AzureSearchConfigurationError("RAG_DISABLE_RAW_CONTENT_LOGGING must be true.")

    endpoint = str(current_app.config.get("AZURE_SEARCH_ENDPOINT", "")).strip()
    if not endpoint:
        raise AzureSearchConfigurationError("AZURE_SEARCH_ENDPOINT is required.")

    index_name = str(current_app.config.get("AZURE_SEARCH_INDEX", "")).strip()
    if not index_name:
        raise AzureSearchConfigurationError("AZURE_SEARCH_INDEX is required.")

    allowed_geography = str(current_app.config.get("AZURE_ALLOWED_GEOGRAPHY", "")).strip()
    if not allowed_geography:
        raise AzureSearchConfigurationError("AZURE_ALLOWED_GEOGRAPHY is required.")

    auth_mode = str(current_app.config.get("AZURE_AUTH_MODE", "")).strip().lower()
    if auth_mode not in {"managed_identity", "api_key"}:
        raise AzureSearchConfigurationError(
            "AZURE_AUTH_MODE must be one of: managed_identity, api_key."
        )

    if auth_mode == "api_key" and not str(current_app.config.get("AZURE_SEARCH_API_KEY", "")).strip():
        raise AzureSearchConfigurationError(
            "AZURE_SEARCH_API_KEY is required when AZURE_AUTH_MODE=api_key."
        )

    return {"endpoint": endpoint, "index_name": index_name}
