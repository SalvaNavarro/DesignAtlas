"""Grounded generation behaviour through the answer-generation seam."""
from backend.services.rag.generators import generate_answer
from backend.services.rag.types import RagCitation


def test_disabled_generation_keeps_excerpts_without_external_calls(app):
    citation = RagCitation("0888", 2, "Design Atlas", "Task", "chunk", "text", "Approved text", "/tasks/0888/2", 1)
    result = generate_answer("question", [citation])
    assert result.status == "excerpts"
    assert result.reason == "azure_disabled"
    assert "Approved text" in result.answer


def test_no_approved_evidence_never_calls_model(app):
    app.config.update(RAG_AZURE_ENABLED=True, RAG_GENERATION_ENABLED=True)
    citation = RagCitation("0888", 2, "Design Atlas", "Task", "chunk", "text", "Unapproved", "/tasks/0888/2", 1)
    def forbidden(*args):
        raise AssertionError("Must not contact Azure")
    result = generate_answer("question", [citation], transport=forbidden)
    assert result.status == "excerpts"
    assert result.reason == "no_approved_evidence"


import json
import pytest
from backend.extensions import db
from backend.models import Task
from backend.services.rag.chunking import build_rag_chunks
from backend.services.rag.projection import citation_from_chunk
from test_rag_chunking import _seed_content


def completion(number=1):
    return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"insufficient": False,
            "paragraphs": [{"text": "Robotic swarms assemble lightweight structures.", "citations": [number]}]})}}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 20}}


def approved_citation(app):
    _seed_content(app)
    return citation_from_chunk(next(c for c in build_rag_chunks() if c.content_type == "text"), 1)


def test_generation_sends_current_approved_evidence_and_preserves_numbering(app, generation_ready):
    approved = approved_citation(app)
    unapproved = RagCitation("other", 1, "Private", "Secret", "unknown", "text", "Do not export", "/tasks/other/1", 1)
    def transport(profile, payload, key, timeout):
        assert "Do not export" not in json.dumps(payload)
        assert "Robotic swarms" in json.dumps(payload)
        assert payload["max_tokens"] == 512
        assert 0 < timeout <= 10
        return completion(2)
    result = generate_answer("How are structures assembled?", [unapproved, approved], transport=transport)
    assert result.status == "generated"
    assert result.answer.endswith("[2]")
    assert result.citation_numbers == [2]


@pytest.mark.parametrize("failure", ["timeout", "bad_citation", "truncated", "refusal"])
def test_generation_failure_keeps_excerpt_answer(app, generation_ready, failure):
    citation = approved_citation(app)
    def transport(*args):
        if failure == "timeout":
            raise TimeoutError()
        data = completion(99 if failure == "bad_citation" else 1)
        if failure == "truncated":
            data["choices"][0]["finish_reason"] = "length"
        if failure == "refusal":
            data["choices"][0]["message"]["refusal"] = "refused"
        return data
    result = generate_answer("question", [citation], transport=transport)
    assert result.status == "excerpts"
    assert citation.snippet in result.answer
    assert result.citation_numbers == []


def test_removed_approval_blocks_stale_azure_passage(app, generation_ready):
    citation = approved_citation(app)
    db.session.get(Task, ("0888", 2)).enable_rag = False
    db.session.commit()
    result = generate_answer("question", [citation], transport=lambda *_: pytest.fail("No model call"))
    assert result.reason == "no_approved_evidence"


def test_generation_switch_does_not_require_disabling_search(app, generation_ready):
    app.config["RAG_GENERATION_ENABLED"] = False
    result = generate_answer("question", [], transport=lambda *_: pytest.fail("No model call"))
    assert result.reason == "generation_disabled"
    assert app.config["RAG_AZURE_ENABLED"] is True


def test_changed_passage_is_not_exported_from_stale_index(app, generation_ready):
    from dataclasses import replace
    citation = replace(approved_citation(app), snippet="Old sensitive text")
    result = generate_answer("question", [citation], transport=lambda *_: pytest.fail("No model call"))
    assert result.reason == "no_approved_evidence"


def test_missing_budget_never_calls_model(app, generation_ready, tmp_path):
    citation = approved_citation(app)
    app.config["RAG_BUDGET_LEDGER_PATH"] = str(tmp_path / "missing.sqlite3")
    result = generate_answer("question", [citation], transport=lambda *_: pytest.fail("No model call"))
    assert result.reason == "budget_unavailable"


def test_api_returns_generation_separately_from_retrieval(app, client, generation_ready, monkeypatch):
    from backend.services.rag import generation_transport
    approved_citation(app)
    monkeypatch.setattr(generation_transport, "complete", lambda *args: completion(1))
    response = client.post("/api/rag", json={"message": "Robotic swarms"})
    assert response.status_code == 200
    assert response.json["generation"]["status"] == "generated"
    assert response.json["retrieval"]["backend"] == "local"
    assert response.json["citations"]
    log = (app.config["LOG_ROOT"] / "azure_resources" / "resources.log").read_text()
    assert "private-model-key" not in log
    assert "Robotic swarms" not in log


def test_master_switch_blocks_even_when_generation_enabled(app, generation_ready):
    citation = approved_citation(app)
    app.config["RAG_AZURE_ENABLED"] = False
    result = generate_answer("question", [citation], transport=lambda *_: pytest.fail("No model call"))
    assert result.reason == "azure_disabled"


def test_stalled_evidence_read_obeys_deadline_and_cannot_start_more_reads(app):
    import threading
    import time
    from backend.services.rag.generation_evidence import approved_evidence
    release = threading.Event()
    finished = threading.Event()
    def stalled_database(_):
        release.wait(2)
        finished.set()
        return []
    started = time.monotonic()
    try:
        with pytest.raises(TimeoutError):
            approved_evidence([], timeout=0.05, load_chunks=stalled_database)
        assert time.monotonic() - started < 0.5
        with pytest.raises(TimeoutError):
            approved_evidence([], timeout=0.05, load_chunks=lambda _: pytest.fail("No second read"))
    finally:
        release.set()
        finished.wait(2)
