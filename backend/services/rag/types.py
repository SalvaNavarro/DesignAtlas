"""Shared RAG data structures."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RagChunk:
    """One searchable content chunk derived from task content."""

    chunk_id: str
    project_id: str
    task_no: int
    project_name: str
    task_name: str
    category_id: int | None
    content_type: str
    text: str
    source_uri: str
    asset_uri: str | None = None
    updated_at: str | None = None


@dataclass(frozen=True)
class RagCitation:
    """One ranked retrieval result returned to the API caller."""

    project_id: str
    task_no: int
    project_name: str
    task_name: str
    chunk_id: str
    content_type: str
    snippet: str
    source_uri: str
    score: float
    source: str = "keyword"

    def to_dict(self) -> dict:
        return {
            "project_id": self.project_id,
            "task_no": self.task_no,
            "project_name": self.project_name,
            "task_name": self.task_name,
            "chunk_id": self.chunk_id,
            "content_type": self.content_type,
            "snippet": self.snippet,
            "source_uri": self.source_uri,
            "score": self.score,
            "source": self.source,
        }


@dataclass(frozen=True)
class RagRetrievalMetadata:
    """Observable retrieval path metadata for a RAG answer."""

    backend: str
    fallback: bool = False
    reason: str | None = None
    status: str = "complete"
    azure: str = "not_selected"
    keyword: str = "success"

    def to_dict(self) -> dict:
        return {
            "backend": self.backend,
            "fallback": self.fallback,
            "reason": self.reason,
            "status": self.status,
            "azure": self.azure,
            "keyword": self.keyword,
        }


@dataclass(frozen=True)
class RagAnswer:
    """Generated RAG answer and source citations."""

    answer: str
    citations: list[RagCitation]
    retrieval: RagRetrievalMetadata | None = None
    generation: dict | None = None

    def __post_init__(self) -> None:
        if self.retrieval is None:
            object.__setattr__(
                self,
                "retrieval",
                RagRetrievalMetadata(backend="local", fallback=False, reason=None),
            )

    def ordered_project_ids(self) -> list[str]:
        seen: set[str] = set()
        ordered: list[str] = []
        for citation in self.citations:
            if citation.project_id not in seen:
                seen.add(citation.project_id)
                ordered.append(citation.project_id)
        return ordered
