"""Tests for Flask app creation and WSGI entrypoint wiring."""

from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest


def _flush_file_handlers(app):
    for handler in app.logger.handlers:
        if isinstance(handler, RotatingFileHandler):
            handler.flush()


def _design_atlas_file_handlers(app):
    return [
        handler
        for handler in app.logger.handlers
        if getattr(handler, "_design_atlas_file_handler", False)
    ]


def test_create_app_uses_test_database_path(app, tmp_path):
    """The app factory should honor the test database environment variable."""

    assert app.config["TESTING"] is True
    assert app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite:///")
    assert str(tmp_path / "test.sqlite3") in app.config["SQLALCHEMY_DATABASE_URI"]


def test_app_registers_expected_routes(app):
    """The current app should register frontend routes and the health endpoint."""

    rules = {rule.rule for rule in app.url_map.iter_rules()}

    assert "/" in rules
    assert "/<path:path>" in rules
    assert "/health" in rules
    assert "/api/health" in rules
    assert "/assets/<path:filename>" in rules
    assert "/preview-assets/<preview_id>/<path:filename>" in rules


def test_app_loads_runtime_path_config_from_environment(app, tmp_path):
    """The app factory should expose the configured runtime folders through Flask config."""

    assert app.config["ASSET_ROOT"] == Path(tmp_path / "assets")
    assert app.config["PREVIEW_ASSETS_ROOT"] == Path(tmp_path / "preview_assets")
    assert app.config["UPLOAD_FOLDER"] == Path(tmp_path / "uploads")
    assert app.config["LOG_ROOT"] == Path(tmp_path / "logs")
    assert Path(tmp_path / "logs").exists()
    assert app.config["APP_ENV"] == "testing"


def test_create_app_does_not_duplicate_file_log_handlers(app):
    """Repeated app creation should not stack duplicate file handlers."""

    from backend import create_app

    create_app()

    assert len(_design_atlas_file_handlers(app)) == 2


def test_app_logs_server_error_responses(app, client, tmp_path):
    """HTTP 5xx responses should be written to the app and error logs."""

    @app.get("/forced-500")
    def forced_500():
        return "nope", 500

    response = client.get("/forced-500")
    _flush_file_handlers(app)

    assert response.status_code == 500
    assert "Request returned HTTP 500" in (tmp_path / "logs" / "app.log").read_text()
    assert "GET /forced-500" in (tmp_path / "logs" / "error.log").read_text()


def test_app_logs_unhandled_exception_tracebacks(app, client, tmp_path):
    """Unhandled exceptions should be written with traceback details."""

    @app.get("/raises")
    def raises():
        raise RuntimeError("boom from logging test")

    with pytest.raises(RuntimeError):
        client.get("/raises")
    _flush_file_handlers(app)

    error_log = (tmp_path / "logs" / "error.log").read_text()
    assert "Unhandled exception during request" in error_log
    assert "RuntimeError: boom from logging test" in error_log
    assert "GET /raises" in error_log


def test_app_entrypoint_exports_flask_app():
    """Root app.py must expose a Flask app object for IIS/wfastcgi."""

    import app as entrypoint

    assert entrypoint.app is not None
    assert hasattr(entrypoint.app, "test_client")
