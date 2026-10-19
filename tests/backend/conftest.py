"""Shared pytest fixtures for the backend test suite.

The fixtures keep tests isolated from local development and IIS by using a
temporary SQLite database and temporary runtime folders for every test.
"""

import importlib
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@pytest.fixture()
def app(tmp_path, monkeypatch):
    """Create a Flask app configured for an isolated test database."""

    database_path = tmp_path / "test.sqlite3"
    asset_root = tmp_path / "assets"
    preview_root = tmp_path / "preview_assets"
    draft_root = tmp_path / "draft_assets"
    upload_root = tmp_path / "uploads"
    log_root = tmp_path / "logs"

    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("DATABASE_PATH", str(database_path))
    monkeypatch.setenv("ASSET_ROOT", str(asset_root))
    monkeypatch.setenv("PREVIEW_ASSETS_ROOT", str(preview_root))
    monkeypatch.setenv("DRAFT_ASSETS_ROOT", str(draft_root))
    monkeypatch.setenv("UPLOAD_FOLDER", str(upload_root))
    monkeypatch.setenv("LOG_ROOT", str(log_root))

    import backend.config
    import backend

    importlib.reload(backend.config)
    importlib.reload(backend)

    flask_app = backend.create_app()
    flask_app.config.update(LOADER_PASSWORD="atlas-demo", RAG_ENVIRONMENT="production", RAG_INDEX_WRITER_ENABLED=True, TESTING=True, RAG_BACKEND="local", RAG_AZURE_ENABLED=False, RAG_GENERATION_ENABLED=False)

    from backend.extensions import db

    with flask_app.app_context():
        db.create_all()
        yield flask_app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    """Return Flask's lightweight in-process HTTP client."""

    return app.test_client()


@pytest.fixture()
def app_with_frontend_dist(tmp_path, monkeypatch):
    """Build an app whose frontend build path can be controlled by a test."""

    def _create(frontend_dist):
        database_path = tmp_path / "test_frontend.sqlite3"
        asset_root = tmp_path / "assets"
        preview_root = tmp_path / "preview_assets"
        draft_root = tmp_path / "draft_assets"
        upload_root = tmp_path / "uploads"
        log_root = tmp_path / "logs"

        monkeypatch.setenv("APP_ENV", "testing")
        monkeypatch.setenv("DATABASE_PATH", str(database_path))
        monkeypatch.setenv("ASSET_ROOT", str(asset_root))
        monkeypatch.setenv("PREVIEW_ASSETS_ROOT", str(preview_root))
        monkeypatch.setenv("DRAFT_ASSETS_ROOT", str(draft_root))
        monkeypatch.setenv("UPLOAD_FOLDER", str(upload_root))
        monkeypatch.setenv("LOG_ROOT", str(log_root))

        import backend.config
        import backend.frontend
        import backend

        importlib.reload(backend.config)
        importlib.reload(backend.frontend)
        importlib.reload(backend)

        monkeypatch.setattr(backend.config, "FRONTEND_DIST", frontend_dist)
        monkeypatch.setattr(backend.frontend, "FRONTEND_DIST", frontend_dist)

        flask_app = backend.create_app()
        flask_app.config.update(LOADER_PASSWORD="atlas-demo", RAG_ENVIRONMENT="production", RAG_INDEX_WRITER_ENABLED=True, TESTING=True, RAG_BACKEND="local", RAG_AZURE_ENABLED=False, RAG_GENERATION_ENABLED=False)
        return flask_app

    return _create


@pytest.fixture()
def azure_ready(app):
    """A verified, fake Free service at the external resource-inspection seam."""
    from datetime import datetime, timezone
    from backend.services.rag.azure_policy import run_preflight

    app.config.update(RAG_AZURE_ENABLED=True, RAG_REQUIRE_PRIVATE_NETWORK=False,
                      AZURE_SEARCH_ENDPOINT="https://demo.search.windows.net", AZURE_SEARCH_INDEX="atlas-project-rag",
                      AZURE_ALLOWED_GEOGRAPHY="uksouth", AZURE_AUTH_MODE="api_key", AZURE_SEARCH_API_KEY="test-only-key")
    resource_id = "/subscriptions/test/resourceGroups/demo/providers/Microsoft.Search/searchServices/demo"

    def verify():
        checklist = {"resource_id": resource_id, "index": app.config["AZURE_SEARCH_INDEX"],
                     "confirmed_at": datetime.now(timezone.utc).isoformat(), "vs_benefit_eligible": True,
                     "spending_limit_enabled": True, "no_billable_dependencies": True,
                     "approved_sample_data": True, "query_admin_keys_separated": True}
        return run_preflight(checklist, inspector=lambda _: {
            "resource_id": resource_id, "sku": "free", "location": "uksouth", "ready": True,
            "indexes": [], "storage_bytes": 0, "documents": 0, "indexers": 0, "skillsets": 0, "paid_features": False,
        })

    verify()
    return verify


@pytest.fixture()
def generation_ready(app, tmp_path):
    from datetime import datetime, timedelta, timezone
    from backend.services.rag.generation_policy import run_generation_preflight
    now = datetime.now(timezone.utc)
    app.config.update(RAG_AZURE_ENABLED=True, RAG_GENERATION_ENABLED=True,
                      AZURE_OPENAI_ENDPOINT="https://demo.openai.azure.com", AZURE_OPENAI_CHAT_DEPLOYMENT="mini",
                      AZURE_OPENAI_API_KEY="private-model-key", AZURE_ALLOWED_GEOGRAPHY="uksouth",
                      RAG_BUDGET_AUTHORITY=True, RAG_BUDGET_LEDGER_PATH=str(tmp_path / "budget.sqlite3"),
                      RAG_BUDGET_API_KEY="test-authority-token-with-at-least-32-characters")
    checklist = {"resource_id": "/subscriptions/test/resourceGroups/demo/providers/Microsoft.CognitiveServices/accounts/demo",
                 "ledger_id": "test-ledger", "confirmed_at": now.isoformat(),
                 "period_start": (now-timedelta(days=1)).isoformat(), "period_end": (now+timedelta(days=20)).isoformat(),
                 "input_usd_per_million": "0.4", "output_usd_per_million": "1.6",
                 "vs_50_credit_confirmed": True, "no_separately_billed_services": True, "approved_llm_processing": True,
                 "single_budget_authority": True, "prices_verified": True, "billing_period_verified": True}
    facts = {"spending_limit": "On", "subscription_state": "Enabled", "sku": "Standard", "ready": True,
             "endpoint": "https://demo.openai.azure.com/", "geography": "UK South", "model": "gpt-4.1-mini",
             "version": "2025-04-14", "format": "OpenAI"}
    run_generation_preflight(checklist, inspector=lambda *_: facts)
    return checklist, facts
