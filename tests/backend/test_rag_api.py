"""Tests for the RAG Prototype HTTP contract."""

from backend.extensions import db
from backend.models import Block, Category, Project, Task, Text, Visibility
from backend.services.rag.retrievers import RagBackendUnavailable
from backend.services.rag.types import RagAnswer, RagCitation

def test_api_rag_rejects_empty_message(client):
    """RAG requests must include a non-empty message."""

    response = client.post("/api/rag", json={"message": "   "})

    assert response.status_code == 400
    assert response.get_json() == {
        "error": "validation_error",
        "message": "A non-empty message is required.",
    }

def test_api_rag_returns_answer_citations_and_project_rollup(app, client):
    """The Keyword Retrieval route should return the browser-facing response contract."""

    _seed_rag_content(app)

    response = client.post("/api/rag", json={"message": "lunar regolith habitat"})

    assert response.status_code == 200
    payload = response.get_json()
    assert set(payload) == {"answer", "citations", "project_ids", "retrieval", "generation"}
    assert payload["answer"]
    assert payload["project_ids"][0] == "0888"
    assert payload["citations"][0]["project_id"] == "0888"
    assert payload["citations"][0]["project_name"] == "Design Atlas"
    assert payload["citations"][0]["source_uri"] == "/tasks/0888/0"
    assert payload["citations"][0]["snippet"]
    assert payload["retrieval"] == {
        "backend": "local",
        "fallback": False,
        "reason": None,
        "status": "complete", "azure": "not_selected", "keyword": "success",
    }

def test_legacy_rag_endpoint_is_removed(app, client):
    """Home Chat uses /api/rag; the compatibility endpoint is retired."""

    assert not any(rule.rule == "/rag" for rule in app.url_map.iter_rules())
    assert client.post("/rag", json={"message": "robot swarm"}).status_code in (404, 405)


def test_api_rag_uses_keyword_retrieval_fallback_when_azure_is_unavailable(monkeypatch, app, client):
    """The HTTP contract should expose degraded Keyword Retrieval Fallback."""

    _seed_rag_content(app, enable_rag=False)

    def unavailable_search_client():
        raise RagBackendUnavailable("Azure unavailable")

    monkeypatch.setattr("backend.services.rag.retrievers.build_search_client", unavailable_search_client)
    app.config.update(
        RAG_BACKEND="azure_search",
        RAG_AZURE_ENABLED=True,
        RAG_SEARCH_FALLBACK_MODE="keyword_on_unavailable",
    )

    response = client.post("/api/rag", json={"message": "lunar regolith habitat"})

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["answer"]
    assert payload["project_ids"] == ["0888"]
    assert payload["citations"][0]["project_id"] == "0888"
    assert payload["retrieval"] == {
        "backend": "keyword",
        "fallback": True,
        "reason": "azure_unavailable",
        "status": "complete", "azure": "unavailable", "keyword": "success",
    }

def test_api_rag_does_not_fallback_for_validation_errors(monkeypatch, app, client):
    """Bad user input should not enter the retrieval path."""

    def fail_if_called():
        raise AssertionError("retrieval should not run")

    monkeypatch.setattr("backend.services.rag.retrievers.build_search_client", fail_if_called)
    app.config.update(
        RAG_BACKEND="azure_search",
        RAG_AZURE_ENABLED=True,
        RAG_SEARCH_FALLBACK_MODE="keyword_on_unavailable",
    )

    response = client.post("/api/rag", json={"message": "   "})

    assert response.status_code == 400
    assert response.get_json() == {
        "error": "validation_error",
        "message": "A non-empty message is required.",
    }

def test_rag_answer_project_rollup_preserves_citation_rank():
    """Project Rollup should deduplicate project IDs without changing rank."""

    answer = RagAnswer(
        answer="answer",
        citations=[
            _citation("B", "B first", 0.9),
            _citation("A", "A second", 0.8),
            _citation("B", "B duplicate", 0.7),
            _citation("C", "C third", 0.6),
        ],
    )

    assert answer.ordered_project_ids() == ["B", "A", "C"]


def _seed_rag_content(app, enable_rag: bool = True) -> None:
    with app.app_context():
        category = Category(category_id=1, name="Research")
        visibility = Visibility(visibility_id=1, name="Internal")
        atlas = Project(project_id="0888", name="Design Atlas", year=2026)
        robotics = Project(project_id="0999", name="Robotics", year=2026)
        lunar_task = Task(
            project=atlas,
            category=category,
            visibility=visibility,
            task_no=0,
            task_year=2026,
            name="Lunar Habitat",
            enable_rag=enable_rag,
        )
        robotics_task = Task(
            project=robotics,
            category=category,
            visibility=visibility,
            task_no=0,
            task_year=2026,
            name="Swarm Robotics",
            enable_rag=enable_rag,
        )
        lunar_block = Block(task=lunar_task, block_no=1, block_type="single-text")
        robotics_block = Block(task=robotics_task, block_no=1, block_type="single-text")
        lunar_text = Text(
            block=lunar_block,
            text_no=0,
            content="Lunar habitat studies use regolith shielding for resilient shelters.",
        )
        robotics_text = Text(
            block=robotics_block,
            text_no=0,
            content="Robot swarm systems inspect lightweight lattice structures.",
        )

        db.session.add_all(
            [
                category,
                visibility,
                atlas,
                robotics,
                lunar_task,
                robotics_task,
                lunar_block,
                robotics_block,
                lunar_text,
                robotics_text,
            ]
        )
        db.session.commit()


def _citation(project_id: str, snippet: str, score: float) -> RagCitation:
    return RagCitation(
        project_id=project_id,
        task_no=0,
        project_name=f"Project {project_id}",
        task_name="Task",
        chunk_id=f"{project_id}_chunk",
        content_type="text",
        snippet=snippet,
        source_uri=f"/tasks/{project_id}/0",
        score=score,
    )
