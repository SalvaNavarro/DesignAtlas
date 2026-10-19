"""Retriever implementations for RAG."""

from __future__ import annotations

import math
import re
from abc import ABC, abstractmethod
from collections import Counter

from flask import current_app

from backend.services.rag.azure_clients import assert_azure_search_configured, build_search_client
from backend.services.rag.chunking import build_keyword_retrieval_chunks
from backend.services.rag.azure_policy import assert_azure_ready
from backend.services.rag.projection import (
    RETRIEVAL_SELECT_FIELDS,
    citation_from_chunk,
    citation_from_index_document,
)
from backend.services.rag.environment import retrieval_task
from backend.services.rag.types import RagCitation, RagChunk

TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


def retrieval_limit() -> int:
    """Apply the prototype citation cap consistently at each retrieval boundary."""
    return max(1, min(int(current_app.config.get("RAG_TOP_K", 8)), 8))

class RagBackendUnavailable(RuntimeError):
    """Raised when a RAG backend is unavailable or misconfigured."""


class RagRetriever(ABC):
    """Search backend boundary."""

    @abstractmethod
    def search(self, question: str, *, user_context: dict | None = None) -> list[RagCitation]:
        """Return ranked citations for a question."""


class LocalRagRetriever(RagRetriever):
    """Deterministic Keyword Retrieval backend for fallback, development, and tests."""

    def search(self, question: str, *, user_context: dict | None = None) -> list[RagCitation]:
        query_terms = _token_counts(question)
        if not query_terms:
            return []

        chunks = build_keyword_retrieval_chunks()
        scored: list[tuple[float, RagChunk]] = []
        for chunk in chunks:
            score = _score_chunk(query_terms, chunk)
            if score > 0:
                scored.append((score, chunk))

        scored.sort(key=lambda item: (-item[0], item[1].chunk_id))
        top_k = retrieval_limit()
        return [citation_from_chunk(chunk, score) for score, chunk in scored[:top_k]]


class AzureSearchRagRetriever(RagRetriever):
    """Azure AI Search retriever."""

    def __init__(self, search_client=None):
        self.search_client = search_client

    def search(self, question: str, *, user_context: dict | None = None) -> list[RagCitation]:
        assert_azure_ready(for_query=True)
        search_client = self.search_client
        if search_client is None:
            assert_azure_search_configured()
            raise RagBackendUnavailable("Azure AI Search client construction is not available.")

        top_k = retrieval_limit()
        search_kwargs = {
            "search_text": question,
            "top": top_k,
            "select": RETRIEVAL_SELECT_FIELDS,
        }
        scope = retrieval_task()
        if scope is not None:
            project_id, task_no = scope
            escaped = project_id.replace("'", "''")
            search_kwargs["filter"] = f"project_id eq '{escaped}' and task_no eq {task_no}"
        results = search_client.search(**search_kwargs)
        return [citation_from_index_document(result) for result in results]


def build_retriever() -> RagRetriever:
    backend = str(current_app.config.get("RAG_BACKEND", "local")).lower()
    if backend == "local":
        return LocalRagRetriever()
    if backend == "azure_search":
        if current_app.config.get("RAG_AZURE_ENABLED") is not True:
            return LocalRagRetriever()
        return AzureSearchRagRetriever(search_client=build_search_client())
    raise RagBackendUnavailable(f"Unsupported RAG backend: {backend}")


def _assert_azure_configuration_ready() -> None:
    assert_azure_search_configured()


def _token_counts(value: str) -> Counter[str]:
    return Counter(token.lower() for token in TOKEN_RE.findall(value))


def _score_chunk(query_terms: Counter[str], chunk: RagChunk) -> float:
    haystack = _token_counts(
        " ".join(
            [
                chunk.project_name,
                chunk.task_name,
                chunk.content_type,
                chunk.text,
            ]
        )
    )
    if not haystack:
        return 0.0

    score = 0.0
    for token, query_count in query_terms.items():
        if token in haystack:
            score += query_count * (1 + math.log1p(haystack[token]))
    return score
