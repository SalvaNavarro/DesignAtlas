"""Tests for RAG logging guardrails."""

import logging

import pytest

from backend.services.rag.ingestion import rebuild_azure_search_index
from backend.services.rag.retrievers import RagBackendUnavailable
from backend.services.rag.service import answer_question
from backend.services.rag.types import RagCitation

def test_rag_query_logs_counts_without_prompt_snippets_or_answer(app, caplog):
    """Query logging should be useful without recording raw content."""

    raw_prompt = "tell me about secret launch codes"
    raw_snippet = "RAW RETRIEVED SNIPPET"
    raw_answer = "RAW GENERATED ANSWER"
    citation = _citation(raw_snippet)

    with app.app_context(), caplog.at_level(logging.INFO, logger=app.logger.name):
        result = answer_question(
            raw_prompt,
            retriever=FakeRetriever([citation]),
            answer_generator=FakeGenerator(raw_answer),
        )

    assert result.answer == raw_answer
    assert "RAG query completed" in caplog.text
    assert "backend=local" in caplog.text
    assert "citations=1" in caplog.text
    assert "projects=1" in caplog.text
    assert raw_prompt not in caplog.text
    assert raw_snippet not in caplog.text
    assert raw_answer not in caplog.text

def test_rag_query_failure_logs_type_without_prompt(app, caplog):
    """Failure logs should not include the user prompt."""

    raw_prompt = "raw failure prompt"

    with app.app_context(), caplog.at_level(logging.WARNING, logger=app.logger.name):
        with pytest.raises(RuntimeError):
            answer_question(raw_prompt, retriever=FailingRetriever())

    assert "RAG query failed" in caplog.text
    assert "error_type=RuntimeError" in caplog.text
    assert raw_prompt not in caplog.text



def test_keyword_retrieval_fallback_logs_mode_reason_and_failure_category_without_raw_content(app, caplog):
    """Fallback logs should diagnose degraded mode without leaking content."""

    raw_prompt = "raw fallback prompt"
    raw_snippet = "RAW FALLBACK SNIPPET"
    raw_answer = "RAW FALLBACK ANSWER"
    app.config.update(
        RAG_BACKEND="azure_search",
        RAG_AZURE_ENABLED=True,
        RAG_SEARCH_FALLBACK_MODE="keyword_on_unavailable",
    )

    with app.app_context(), caplog.at_level(logging.INFO, logger=app.logger.name):
        result = answer_question(
            raw_prompt,
            retriever=UnavailableRetriever(),
            fallback_retriever=FakeRetriever([_citation(raw_snippet)]),
            answer_generator=FakeGenerator(raw_answer),
        )

    assert result.answer == raw_answer
    assert "RAG query completed" in caplog.text
    assert "backend=keyword" in caplog.text
    assert "fallback_mode=keyword_on_unavailable" in caplog.text
    assert "fallback=True" in caplog.text
    assert "reason=azure_unavailable" in caplog.text
    assert "error_type=RagBackendUnavailable" in caplog.text
    assert raw_prompt not in caplog.text
    assert raw_snippet not in caplog.text
    assert raw_answer not in caplog.text

def test_rag_ingestion_logs_counts_without_raw_chunk_text(app, caplog, azure_ready):
    """Ingestion logs should expose operational counts only."""

    app.config["AZURE_SEARCH_INDEX"] = "atlas-rag-test"
    azure_ready()
    raw_chunk_text = "RAW CHUNK TEXT MUST NOT LOG"
    search_client = FakeSearchClient(existing_document_ids=["old-1"])
    documents = [_document("new-1", raw_chunk_text)]

    with app.app_context(), caplog.at_level(logging.INFO, logger=app.logger.name):
        result = rebuild_azure_search_index(
            index_admin_client=FakeIndexAdminClient(),
            search_client=search_client,
            documents=documents,
        )

    assert result["documents_uploaded"] == 1
    assert "RAG Azure rebuild started" in caplog.text
    assert "index=atlas-rag-test" in caplog.text
    assert "documents=1" in caplog.text
    assert "deleted=1" in caplog.text
    assert "failures=0" in caplog.text
    assert raw_chunk_text not in caplog.text


def _citation(snippet: str) -> RagCitation:
    return RagCitation(
        project_id="0888",
        task_no=0,
        project_name="Design Atlas",
        task_name="Task",
        chunk_id="chunk-1",
        content_type="text",
        snippet=snippet,
        source_uri="/tasks/0888/0",
        score=1.0,
    )


def _document(document_id: str, text: str) -> dict:
    return {
        "id": document_id,
        "project_id": "0888",
        "task_no": 0,
        "project_name": "Design Atlas",
        "task_name": "Task",
        "category_id": 1,
        "content_type": "text",
        "chunk_text": text,
        "source_uri": "/tasks/0888/0",
        "asset_uri": None,
        "updated_at": None,
    }


class FakeRetriever:
    def __init__(self, citations: list[RagCitation]):
        self.citations = citations

    def search(self, question: str, *, user_context: dict | None = None) -> list[RagCitation]:
        return self.citations


class FailingRetriever:
    def search(self, question: str, *, user_context: dict | None = None) -> list[RagCitation]:
        raise RuntimeError("failure includes no raw data")


class FakeGenerator:
    def __init__(self, answer: str):
        self.answer = answer

    def generate(self, question: str, citations: list[RagCitation]) -> str:
        return self.answer


class FakeIndexAdminClient:
    def create_or_update_index(self, index: dict):
        return None


from rag_support import SearchDocuments


class FakeSearchClient(SearchDocuments):
    pass


class UnavailableRetriever:
    def search(self, question: str, *, user_context: dict | None = None) -> list[RagCitation]:
        raise RagBackendUnavailable("Azure unavailable")
