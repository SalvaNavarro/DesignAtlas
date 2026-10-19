"""
Holds environment and shared variables.
"""

from pathlib import Path
import os
from dotenv import load_dotenv

# Main paths
BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIST = Path(os.environ.get("FRONTEND_DIST", BASE_DIR / "frontend" / "dist"))

# Load .env if it exists
# Note: load_dotenv won't replace existing environment variables on the server
load_dotenv(BASE_DIR / ".env")

# Main environment variables
class Config:
    """Application configuration loaded from environment variables and defaults."""

    SQLALCHEMY_DATABASE_URI = (
        f"sqlite:///{os.environ.get('DATABASE_PATH', BASE_DIR / 'local.sqlite3')}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    ASSET_ROOT = Path(os.environ.get("ASSET_ROOT", BASE_DIR / "shared" / "assets"))
    PREVIEW_ASSETS_ROOT = Path(
        os.environ.get("PREVIEW_ASSETS_ROOT", BASE_DIR / "shared" / "preview_assets")
    )
    DRAFT_ASSETS_ROOT = Path(
        os.environ.get("DRAFT_ASSETS_ROOT", BASE_DIR / "shared" / "draft_assets")
    )
    UPLOAD_FOLDER = Path(
        os.environ.get("UPLOAD_FOLDER", BASE_DIR / "shared" / "uploads")
    )
    LOG_ROOT = Path(os.environ.get("LOG_ROOT", BASE_DIR / "shared" / "logs"))
    APP_ENV = os.environ.get("APP_ENV", "development")
    LOADER_PASSWORD = os.environ.get("LOADER_PASSWORD", "demo")
    # APP_ENV describes Flask hosting; IIS uses production mode on both sites.
    RAG_ENVIRONMENT = os.environ.get("RAG_ENVIRONMENT", "development")
    RAG_INDEX_WRITER_ENABLED = os.environ.get("RAG_INDEX_WRITER_ENABLED", "false").lower() == "true"
    RAG_TESTER_STATE_PATH = Path(os.environ.get("RAG_TESTER_STATE_PATH", LOG_ROOT / "rag-tester.json"))
    RAG_BACKEND = os.environ.get("RAG_BACKEND", "azure_search")
    RAG_AZURE_ENABLED = os.environ.get("RAG_AZURE_ENABLED", "false").lower() == "true"
    RAG_SEARCH_FALLBACK_MODE = os.environ.get("RAG_SEARCH_FALLBACK_MODE", "keyword_on_unavailable")
    RAG_TOP_K = int(os.environ.get("RAG_TOP_K", "8"))
    RAG_REQUIRE_PRIVATE_NETWORK = (
        os.environ.get("RAG_REQUIRE_PRIVATE_NETWORK", "true").lower() == "true"
    )
    RAG_DISABLE_RAW_CONTENT_LOGGING = (
        os.environ.get("RAG_DISABLE_RAW_CONTENT_LOGGING", "true").lower() == "true"
    )
    AZURE_AUTH_MODE = os.environ.get("AZURE_AUTH_MODE", "api_key")
    AZURE_ALLOWED_GEOGRAPHY = os.environ.get("AZURE_ALLOWED_GEOGRAPHY", "")
    AZURE_SEARCH_ENDPOINT = os.environ.get("AZURE_SEARCH_ENDPOINT", "")
    AZURE_SEARCH_INDEX = os.environ.get("AZURE_SEARCH_INDEX", "atlas-project-rag")
    AZURE_SEARCH_API_KEY = os.environ.get("AZURE_SEARCH_API_KEY", "")
    AZURE_OPENAI_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT", "")
    AZURE_OPENAI_EMBEDDING_DEPLOYMENT = os.environ.get(
        "AZURE_OPENAI_EMBEDDING_DEPLOYMENT", ""
    )
    AZURE_OPENAI_EMBEDDING_MODEL = os.environ.get(
        "AZURE_OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"
    )
    AZURE_OPENAI_EMBEDDING_DIMENSIONS = int(
        os.environ.get("AZURE_OPENAI_EMBEDDING_DIMENSIONS", "1536")
    )
    AZURE_OPENAI_CHAT_DEPLOYMENT = os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT", "")


    RAG_GENERATION_ENABLED = os.environ.get("RAG_GENERATION_ENABLED", "false").lower() == "true"
    AZURE_OPENAI_API_KEY = os.environ.get("AZURE_OPENAI_API_KEY", "")
    RAG_BUDGET_AUTHORITY = os.environ.get("RAG_BUDGET_AUTHORITY", "false").lower() == "true"
    RAG_BUDGET_LEDGER_PATH = os.environ.get("RAG_BUDGET_LEDGER_PATH", "")
    RAG_BUDGET_URL = os.environ.get("RAG_BUDGET_URL", "")
    RAG_BUDGET_API_KEY = os.environ.get("RAG_BUDGET_API_KEY", "")
