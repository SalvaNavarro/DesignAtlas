"""Azure-first retrieval, keyword supplementation, and deterministic answers."""

from __future__ import annotations

from dataclasses import replace

from flask import current_app
from azure.core.exceptions import ClientAuthenticationError, HttpResponseError, ServiceRequestError, ServiceResponseError

from backend.services.rag.azure_clients import AzureSearchConfigurationError
from backend.services.rag.azure_policy import AzurePolicyError, resource_log
from backend.services.rag.generators import RagAnswerGenerator, GeneratedAnswer, generate_answer
from backend.services.rag.retrievers import LocalRagRetriever, RagBackendUnavailable, RagRetriever, build_retriever, retrieval_limit
from backend.services.rag.types import RagAnswer, RagCitation, RagRetrievalMetadata

FALLBACK_DISABLED = "disabled"
FALLBACK_KEYWORD_ON_UNAVAILABLE = "keyword_on_unavailable"


def answer_question(question: str, *, user_context: dict | None = None,
                    retriever: RagRetriever | None = None,
                    fallback_retriever: RagRetriever | None = None,
                    answer_generator: RagAnswerGenerator | None = None) -> RagAnswer:
    """Return Azure-first citations; generation errors never trigger retrieval fallback."""
    backend = str(current_app.config.get("RAG_BACKEND", "azure_search")).lower()
    mode = str(current_app.config.get("RAG_SEARCH_FALLBACK_MODE", FALLBACK_KEYWORD_ON_UNAVAILABLE)).lower()
    if mode not in {FALLBACK_DISABLED, FALLBACK_KEYWORD_ON_UNAVAILABLE}:
        raise RagBackendUnavailable("RAG_SEARCH_FALLBACK_MODE must be one of: disabled, keyword_on_unavailable.")
    if backend not in {"local", "azure_search"}:
        raise RagBackendUnavailable(f"Unsupported RAG backend: {backend}")
    enabled = current_app.config.get("RAG_AZURE_ENABLED") is True
    keyword = fallback_retriever or LocalRagRetriever()
    if backend == "local" or not enabled:
        if not enabled:
            resource_log("query", "disabled")
        try:
            citations = _search(retriever if backend == "local" and retriever is not None else keyword,
                                question, user_context, "keyword")
        except Exception as exc:
            _log_failure("keyword", exc)
            raise RagBackendUnavailable("Keyword Retrieval is unavailable.") from None
        metadata = RagRetrievalMetadata(
            backend="local" if backend == "local" else "keyword",
            reason=None if backend == "local" else "azure_disabled",
            azure="not_selected" if backend == "local" else "disabled",
        )
    else:
        try:
            citations = _search(retriever or build_retriever(), question, user_context, "azure_search")
        except Exception as exc:
            _log_failure("azure_search", exc)
            if not _is_azure_unavailable(exc):
                raise
            if mode == FALLBACK_DISABLED:
                raise RagBackendUnavailable("Azure retrieval is unavailable.") from None
            try:
                citations = _search(keyword, question, user_context, "keyword")
            except Exception as keyword_error:
                _log_failure("keyword", keyword_error)
                raise RagBackendUnavailable("Azure retrieval and Keyword Retrieval are unavailable.") from None
            metadata = RagRetrievalMetadata(backend="keyword", fallback=True, reason="azure_unavailable", azure="unavailable")
        else:
            try:
                supplement = _search(keyword, question, user_context, "keyword")
            except Exception as exc:
                _log_failure("keyword", exc)
                metadata = RagRetrievalMetadata(backend="azure_search", status="partial", reason="keyword_unavailable",
                                                azure="success", keyword="unavailable")
            else:
                azure_ids = {item.chunk_id for item in citations}
                citations += [item for item in supplement if item.chunk_id not in azure_ids]
                metadata = RagRetrievalMetadata(backend="mixed", azure="success")

    # Deliberately outside the retrieval exception handlers.
    generated = (GeneratedAnswer(answer_generator.generate(question, citations)) if answer_generator
                 else generate_answer(question, citations))
    result = RagAnswer(answer=generated.answer, citations=citations, retrieval=metadata, generation=generated.metadata())
    current_app.logger.info(
        "RAG query completed backend=%s fallback_mode=%s fallback=%s reason=%s status=%s citations=%s projects=%s",
        metadata.backend, mode, metadata.fallback, metadata.reason, metadata.status,
        len(citations), len(result.ordered_project_ids()),
    )
    return result


def _search(retriever, question: str, context: dict | None, source: str) -> list[RagCitation]:
    top_k = retrieval_limit()
    return [replace(item, source=source) for item in retriever.search(question, user_context=context)[:top_k]]


def _is_azure_unavailable(exc: Exception) -> bool:
    if isinstance(exc, (RagBackendUnavailable, AzureSearchConfigurationError, AzurePolicyError, TimeoutError, ConnectionError,
                        ServiceRequestError, ServiceResponseError, ClientAuthenticationError)):
        return True
    if isinstance(exc, HttpResponseError):
        return exc.status_code in {401, 403, 429} or (isinstance(exc.status_code, int) and exc.status_code >= 500)
    return False


def _log_failure(backend: str, exc: Exception) -> None:
    resource_log("query", "failed", error_type=exc.__class__.__name__)
    current_app.logger.warning("RAG query failed backend=%s error_type=%s", backend, exc.__class__.__name__)
