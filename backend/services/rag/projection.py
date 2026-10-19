"""Projection helpers for the RAG Content Chunk contract."""

from __future__ import annotations

from backend.services.rag.types import RagChunk, RagCitation

INDEX_DOCUMENT_FIELDS = [
    "id",
    "project_id",
    "task_no",
    "project_name",
    "task_name",
    "category_id",
    "content_type",
    "chunk_text",
    "source_uri",
    "asset_uri",
    "updated_at",
]

RETRIEVAL_SELECT_FIELDS = [
    "id",
    "project_id",
    "task_no",
    "project_name",
    "task_name",
    "content_type",
    "chunk_text",
    "source_uri",
]


def chunk_to_index_document(chunk: RagChunk) -> dict:
    """Return the Azure Search document representation for a Content Chunk."""

    return {
        "id": chunk.chunk_id,
        "project_id": chunk.project_id,
        "task_no": chunk.task_no,
        "project_name": chunk.project_name,
        "task_name": chunk.task_name,
        "category_id": chunk.category_id,
        "content_type": chunk.content_type,
        "chunk_text": chunk.text,
        "source_uri": chunk.source_uri,
        "asset_uri": chunk.asset_uri,
        "updated_at": chunk.updated_at,
    }


def citation_from_chunk(chunk: RagChunk, score: float) -> RagCitation:
    """Return a citation from a local Content Chunk match."""

    return RagCitation(
        project_id=chunk.project_id,
        task_no=chunk.task_no,
        project_name=chunk.project_name,
        task_name=chunk.task_name,
        chunk_id=chunk.chunk_id,
        content_type=chunk.content_type,
        snippet=chunk.text,
        source_uri=chunk.source_uri,
        score=round(score, 6),
    )


def citation_from_index_document(document: dict) -> RagCitation:
    """Return a citation from a retrieved index document."""

    return RagCitation(
        project_id=str(document["project_id"]),
        task_no=int(document["task_no"]),
        project_name=str(document["project_name"]),
        task_name=str(document["task_name"]),
        chunk_id=str(document["id"]),
        content_type=str(document["content_type"]),
        snippet=str(document["chunk_text"]),
        source_uri=str(document["source_uri"]),
        score=float(document.get("@search.score", document.get("score", 0.0))),
        source="azure_search",
    )
