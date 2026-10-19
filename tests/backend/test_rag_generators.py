"""Tests for grounded RAG answer generation."""

from backend.services.rag.generators import SimpleRagAnswerGenerator
from backend.services.rag.retrievers import RagBackendUnavailable
from backend.services.rag.service import answer_question
from backend.services.rag.types import RagCitation

def test_simple_generator_uses_only_retrieved_snippets():
    """The simple generator should not add facts outside citations."""

    citations = [
        _citation("Design Atlas", "Lunar habitats use regolith shielding."),
        _citation("Robotics", "Swarm robots inspect lattice structures."),
    ]

    answer = SimpleRagAnswerGenerator().generate("What is the launch date?", citations)

    assert answer == (
        "Design Atlas / Task: Lunar habitats use regolith shielding. "
        "Robotics / Task: Swarm robots inspect lattice structures."
    )
    assert "launch date" not in answer.lower()

def test_simple_generator_returns_insufficient_material_for_empty_results():
    """No citations means no grounded answer is available."""

    answer = SimpleRagAnswerGenerator().generate("What is the launch date?", [])

    assert answer == "The available project material does not answer the question."

def test_answer_question_uses_swappable_retriever_and_generator(app):
    """RAG service orchestration should depend on explicit boundaries."""

    citation = _citation("Design Atlas", "Retrieved snippet")
    retriever = FakeRetriever([citation])
    generator = FakeGenerator("generated from boundary")

    result = answer_question(
        "question",
        retriever=retriever,
        answer_generator=generator,
        user_context={"user": "test"},
    )

    assert retriever.calls == [("question", {"user": "test"})]
    assert generator.calls == [("question", [citation])]
    assert result.answer == "generated from boundary"
    assert result.citations == [citation]



def test_answer_question_reports_primary_retrieval_metadata(app):
    """RAG answers should report the retrieval path that served them."""

    citation = _citation("Design Atlas", "Retrieved snippet")

    result = answer_question(
        "question",
        retriever=FakeRetriever([citation]),
        answer_generator=FakeGenerator("generated"),
    )

    assert result.retrieval.to_dict() == {
        "backend": "local",
        "fallback": False,
        "reason": None,
        "status": "complete", "azure": "not_selected", "keyword": "success",
    }

def test_answer_question_uses_keyword_retrieval_fallback_when_azure_is_unavailable(app):
    """Configured fallback should use Keyword Retrieval for technical Azure failures."""

    citation = _citation("Design Atlas", "Keyword fallback snippet")
    primary = FailingUnavailableRetriever()
    fallback = FakeRetriever([citation])
    generator = FakeGenerator("fallback answer")
    app.config.update(
        RAG_BACKEND="azure_search",
        RAG_AZURE_ENABLED=True,
        RAG_SEARCH_FALLBACK_MODE="keyword_on_unavailable",
    )

    with app.app_context():
        result = answer_question(
            "question",
            retriever=primary,
            fallback_retriever=fallback,
            answer_generator=generator,
        )

    assert primary.calls == [("question", None)]
    assert fallback.calls == [("question", None)]
    assert generator.calls == [("question", [citation])]
    assert result.answer == "fallback answer"
    assert result.retrieval.to_dict() == {
        "backend": "keyword",
        "fallback": True,
        "reason": "azure_unavailable",
        "status": "complete", "azure": "unavailable", "keyword": "success",
    }

def test_answer_question_supplements_successful_empty_azure_results(app):
    """A successful Azure no-match gets keyword supplementation, not an outage claim."""

    fallback = FakeRetriever([_citation("Design Atlas", "Should not be used")])
    generator = FakeGenerator("no material")
    app.config.update(
        RAG_BACKEND="azure_search",
        RAG_AZURE_ENABLED=True,
        RAG_SEARCH_FALLBACK_MODE="keyword_on_unavailable",
    )

    with app.app_context():
        result = answer_question(
            "question",
            retriever=FakeRetriever([]),
            fallback_retriever=fallback,
            answer_generator=generator,
        )

    assert fallback.calls == [("question", None)]
    assert result.citations == fallback.citations
    assert result.retrieval.to_dict() == {
        "backend": "mixed",
        "fallback": False,
        "reason": None,
        "status": "complete", "azure": "success", "keyword": "success",
    }

def test_answer_question_preserves_unavailable_error_when_fallback_is_disabled(app):
    """Disabled fallback should leave Azure unavailability visible."""

    app.config.update(
        RAG_BACKEND="azure_search",
        RAG_AZURE_ENABLED=True,
        RAG_SEARCH_FALLBACK_MODE="disabled",
    )

    with app.app_context():
        try:
            answer_question(
                "question",
                retriever=FailingUnavailableRetriever(),
                fallback_retriever=FakeRetriever([_citation("Design Atlas", "unused")]),
            )
        except RagBackendUnavailable as exc:
            assert "Azure retrieval is unavailable." == str(exc)
        else:
            raise AssertionError("fallback should not hide unavailable Azure when disabled")

def _citation(project_name: str, snippet: str) -> RagCitation:
    return RagCitation(
        project_id=project_name.lower(),
        task_no=0,
        project_name=project_name,
        task_name="Task",
        chunk_id=f"{project_name.lower()}_chunk",
        content_type="text",
        snippet=snippet,
        source_uri=f"/tasks/{project_name.lower()}/0",
        score=1.0,
    )


class FakeRetriever:
    def __init__(self, citations: list[RagCitation]):
        self.citations = citations
        self.calls: list[tuple[str, dict | None]] = []

    def search(self, question: str, *, user_context: dict | None = None) -> list[RagCitation]:
        self.calls.append((question, user_context))
        return self.citations


class FakeGenerator:
    def __init__(self, answer: str):
        self.answer = answer
        self.calls: list[tuple[str, list[RagCitation]]] = []

    def generate(self, question: str, citations: list[RagCitation]) -> str:
        self.calls.append((question, citations))
        return self.answer


class FailingUnavailableRetriever:
    def __init__(self):
        self.calls: list[tuple[str, dict | None]] = []

    def search(self, question: str, *, user_context: dict | None = None) -> list[RagCitation]:
        self.calls.append((question, user_context))
        raise RagBackendUnavailable("Azure unavailable")
