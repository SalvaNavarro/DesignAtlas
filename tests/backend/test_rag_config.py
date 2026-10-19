"""Tests for RAG backend configuration behavior."""

from backend.services.rag.retrievers import (
    AzureSearchRagRetriever,
    LocalRagRetriever,
    RagBackendUnavailable,
    build_retriever,
)

def test_rag_backend_local_selects_keyword_fallback(app):
    """The local backend should be the explicit offline fallback."""

    app.config["RAG_BACKEND"] = "local"

    with app.app_context():
        retriever = build_retriever()

    assert isinstance(retriever, LocalRagRetriever)

def test_rag_backend_azure_search_selects_azure_retriever(monkeypatch, app, azure_ready):
    """The Azure backend should be selected only by its explicit backend name."""

    fake_client = object()
    monkeypatch.setattr("backend.services.rag.retrievers.build_search_client", lambda: fake_client)
    app.config["RAG_BACKEND"] = "azure_search"

    with app.app_context():
        retriever = build_retriever()

    assert isinstance(retriever, AzureSearchRagRetriever)
    assert retriever.search_client is fake_client

def test_rag_backend_chroma_is_not_advertised_without_real_support(app):
    """Chroma should stay unsupported until a real Chroma adapter exists."""

    app.config["RAG_BACKEND"] = "chroma"

    with app.app_context():
        try:
            build_retriever()
        except RagBackendUnavailable as exc:
            assert "Unsupported RAG backend: chroma" == str(exc)
        else:
            raise AssertionError("chroma backend should not be available")

def test_rag_config_does_not_expose_confidentiality_enforcement_flag(app):
    """This remediation phase should not imply confidentiality filtering is active."""

    assert "RAG_IGNORE_CONFIDENTIALITY" not in app.config

def test_rag_search_fallback_mode_defaults_to_keyword_on_unavailable(app):
    assert app.config["RAG_SEARCH_FALLBACK_MODE"] == "keyword_on_unavailable"

def test_unsupported_rag_search_fallback_mode_fails_clearly(app):
    from backend.services.rag.service import answer_question

    app.config["RAG_SEARCH_FALLBACK_MODE"] = "local_fallback"

    with app.app_context():
        try:
            answer_question("question")
        except RagBackendUnavailable as exc:
            assert "RAG_SEARCH_FALLBACK_MODE must be one of" in str(exc)
        else:
            raise AssertionError("unsupported fallback mode should fail clearly")


def test_azure_defaults_to_explicit_opt_in(monkeypatch):
    # Test absent configuration, independently of the operator's working demo .env.
    import dotenv
    from pathlib import Path
    import runpy
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: None)
    for name in ("RAG_BACKEND", "RAG_AZURE_ENABLED", "RAG_GENERATION_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    config = runpy.run_path(str(Path(__file__).resolve().parents[2] / "backend" / "config.py"))["Config"]
    assert config.RAG_BACKEND == "azure_search"
    assert config.RAG_AZURE_ENABLED is False
    assert config.RAG_GENERATION_ENABLED is False
