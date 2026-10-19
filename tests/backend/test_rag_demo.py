"""Public orchestration contract for the Azure-first demonstration."""

import pytest

from backend.services.rag.service import answer_question
from backend.services.rag.types import RagCitation


class Results:
    def __init__(self, citations=(), error=None):
        self.citations = list(citations)
        self.error = error

    def search(self, question, *, user_context=None):
        if self.error:
            raise self.error
        return self.citations


def citation(chunk_id, task_no=0, score=1):
    return RagCitation("0888", task_no, "Design Atlas", "Task", chunk_id, "text", "Sample text", f"/tasks/0888/{task_no}", score)


def test_azure_off_keeps_keyword_search_without_touching_azure(app):
    app.config.update(RAG_BACKEND="azure_search", RAG_AZURE_ENABLED=False)
    result = answer_question(
        "sample",
        retriever=Results(error=AssertionError("Azure must not be called")),
        fallback_retriever=Results([citation("keyword")]),
    )
    assert result.citations[0].source == "keyword"
    assert result.retrieval.to_dict() == {
        "backend": "keyword", "fallback": False, "reason": "azure_disabled",
        "status": "complete", "azure": "disabled", "keyword": "success",
    }


def test_mixed_retrieval_preserves_engine_rank_and_citation_provenance(app):
    app.config.update(RAG_BACKEND="azure_search", RAG_AZURE_ENABLED=True)
    result = answer_question(
        "sample", retriever=Results([citation("azure", 0, 1)]),
        fallback_retriever=Results([citation("azure", 0, 100), citation("keyword", 1, 99)]),
    )
    assert [(c.chunk_id, c.source) for c in result.citations] == [("azure", "azure_search"), ("keyword", "keyword")]
    assert result.ordered_project_ids() == ["0888"]
    assert result.retrieval.backend == "mixed"
    assert result.retrieval.fallback is False


def test_empty_azure_is_supplemented_without_outage_claim(app):
    app.config.update(RAG_BACKEND="azure_search", RAG_AZURE_ENABLED=True)
    result = answer_question("sample", retriever=Results(), fallback_retriever=Results([citation("keyword")]))
    assert result.citations[0].source == "keyword"
    assert result.retrieval.azure == "success"
    assert result.retrieval.fallback is False


def test_keyword_failure_retains_azure_with_partial_status(app):
    app.config.update(RAG_BACKEND="azure_search", RAG_AZURE_ENABLED=True)
    result = answer_question("sample", retriever=Results([citation("azure")]), fallback_retriever=Results(error=RuntimeError("private failure")))
    assert result.citations[0].source == "azure_search"
    assert result.retrieval.status == "partial"
    assert result.retrieval.keyword == "unavailable"


def test_generation_timeout_does_not_trigger_keyword_fallback(app):
    class FailingGenerator:
        def generate(self, question, citations):
            raise TimeoutError("generation failed")

    app.config.update(RAG_BACKEND="azure_search", RAG_AZURE_ENABLED=True, RAG_SEARCH_FALLBACK_MODE="keyword_on_unavailable")
    with pytest.raises(TimeoutError, match="generation failed"):
        answer_question("sample", retriever=Results(), fallback_retriever=Results(), answer_generator=FailingGenerator())


def test_keyword_failure_when_azure_off_is_unavailable(app):
    from backend.services.rag.retrievers import RagBackendUnavailable
    app.config.update(RAG_BACKEND="azure_search", RAG_AZURE_ENABLED=False)
    with pytest.raises(RagBackendUnavailable):
        answer_question("sample", fallback_retriever=Results(error=RuntimeError("private details")))


def test_citations_are_capped_per_engine_without_refill(app):
    app.config.update(RAG_BACKEND="azure_search", RAG_AZURE_ENABLED=True, RAG_TOP_K=8)
    result = answer_question("sample", retriever=Results([citation(f"azure-{n}") for n in range(10)]),
                             fallback_retriever=Results([citation(f"keyword-{n}", 1) for n in range(10)]))
    assert len(result.citations) == 16
    assert [c.chunk_id for c in result.citations[:2]] == ["azure-0", "azure-1"]
    assert result.citations[8].chunk_id == "keyword-0"


@pytest.mark.parametrize("enabled", [False, True])
def test_log_destination_failure_preserves_keyword_retrieval(app, monkeypatch, enabled):
    from backend.services.rag import azure_policy

    def fail_handler(*args, **kwargs):
        raise OSError("unwritable log destination")

    monkeypatch.setattr(azure_policy, "RotatingFileHandler", fail_handler)
    app.config.update(RAG_BACKEND="azure_search", RAG_AZURE_ENABLED=enabled,
                      RAG_SEARCH_FALLBACK_MODE="keyword_on_unavailable")
    result = answer_question("sample", retriever=Results(error=TimeoutError()),
                             fallback_retriever=Results([citation("keyword")]))
    assert result.citations[0].source == "keyword"
