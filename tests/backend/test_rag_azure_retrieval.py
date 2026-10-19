"""Tests for Azure Search retrieval mapping using fake clients."""

import pytest

from backend.services.rag.retrievers import AzureSearchRagRetriever


pytestmark = pytest.mark.usefixtures("azure_ready")

def test_azure_search_retriever_maps_results_to_ranked_citations(app):
    """Azure results should map into shared citations without losing rank."""

    search_client = FakeSearchClient(
        [
            _result("0888_0_1_text_0_0000", "0888", 0, "Design Atlas", "Habitat", 3.2),
            _result("0999_1_2_text_0_0000", "0999", 1, "Robotics", "Swarm", 2.1),
        ]
    )
    retriever = AzureSearchRagRetriever(search_client=search_client)

    app.config["RAG_TOP_K"] = 2
    with app.app_context():
        citations = retriever.search("lunar structures")

    assert search_client.calls == [
        {
            "search_text": "lunar structures",
            "top": 2,
            "select": [
                "id",
                "project_id",
                "task_no",
                "project_name",
                "task_name",
                "content_type",
                "chunk_text",
                "source_uri",
            ],
        }
    ]
    assert [citation.project_id for citation in citations] == ["0888", "0999"]
    assert citations[0].chunk_id == "0888_0_1_text_0_0000"
    assert citations[0].project_name == "Design Atlas"
    assert citations[0].task_name == "Habitat"
    assert citations[0].snippet == "Chunk for 0888_0_1_text_0_0000"
    assert citations[0].source_uri == "/tasks/0888/0"
    assert citations[0].score == 3.2


def test_azure_search_retriever_supports_project_rollup_rank(app):
    """Mapped Azure citations should preserve ordering for Project Rollup."""

    retriever = AzureSearchRagRetriever(
        search_client=FakeSearchClient(
            [
                _result("b", "B", 0, "Project B", "Task", 4.0),
                _result("a", "A", 0, "Project A", "Task", 3.0),
                _result("b2", "B", 1, "Project B", "Other Task", 2.0),
            ]
        )
    )

    with app.app_context():
        citations = retriever.search("anything")

    assert [citation.project_id for citation in citations] == ["B", "A", "B"]


def _result(
    chunk_id: str,
    project_id: str,
    task_no: int,
    project_name: str,
    task_name: str,
    score: float,
) -> dict:
    return {
        "id": chunk_id,
        "project_id": project_id,
        "task_no": task_no,
        "project_name": project_name,
        "task_name": task_name,
        "content_type": "text",
        "chunk_text": f"Chunk for {chunk_id}",
        "source_uri": f"/tasks/{project_id}/{task_no}",
        "@search.score": score,
    }


class FakeSearchClient:
    def __init__(self, results: list[dict]):
        self.results = results
        self.calls: list[dict] = []

    def search(self, *, search_text: str, top: int, select: list[str]):
        self.calls.append(
            {
                "search_text": search_text,
                "top": top,
                "select": select,
            }
        )
        return self.results[:top]
