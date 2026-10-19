"""
Starts the application.
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from flask import Flask, has_request_context, request
from backend.config import Config
from backend.extensions import db, migrate
from backend.frontend import frontend_bp

# routes
from backend.api import api_bp, register_legacy_health_route


class RequestFormatter(logging.Formatter):
    """Add request details to log records when a request is active."""

    def format(self, record):
        if has_request_context():
            record.request_method = request.method
            record.request_path = request.path
        else:
            record.request_method = "-"
            record.request_path = "-"

        return super().format(record)


def create_app():
    # frontend_bp serves built files and React deep links. Flask's automatic
    # root static route would shadow its fallback and return 404 for new tabs.
    app = Flask(__name__, static_folder=None)

    app.config.from_object(Config)
    _configure_logging(app)

    db.init_app(app)
    migrate.init_app(app, db)

    # Import models after db exists, before migrations need metadata.
    import backend.models  # noqa: F401

    # register routes
    app.register_blueprint(frontend_bp)
    app.register_blueprint(api_bp)
    from backend.services.rag.budget_api import budget_bp
    app.register_blueprint(budget_bp)
    register_legacy_health_route(app)

    @app.after_request
    def log_server_error_response(response):
        if response.status_code >= 500:
            app.logger.error(
                "Request returned HTTP %s",
                response.status_code,
                extra={"status_code": response.status_code},
            )
        return response

    @app.teardown_request
    def log_unhandled_exception(error):
        if error is not None:
            app.logger.error(
                "Unhandled exception during request",
                exc_info=(type(error), error, error.__traceback__),
            )

    return app


def _configure_logging(app):
    log_root = Path(app.config["LOG_ROOT"])
    log_root.mkdir(parents=True, exist_ok=True)

    logger = app.logger
    logger.setLevel(logging.INFO)

    for handler in list(logger.handlers):
        if getattr(handler, "_design_atlas_file_handler", False):
            logger.removeHandler(handler)
            handler.close()

    formatter = RequestFormatter(
        "%(asctime)s %(levelname)s [%(name)s] "
        "%(request_method)s %(request_path)s %(message)s"
    )

    app_handler = RotatingFileHandler(
        log_root / "app.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    app_handler.setLevel(logging.INFO)
    app_handler.setFormatter(formatter)
    app_handler._design_atlas_file_handler = True

    error_handler = RotatingFileHandler(
        log_root / "error.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(formatter)
    error_handler._design_atlas_file_handler = True

    logger.addHandler(app_handler)
    logger.addHandler(error_handler)
