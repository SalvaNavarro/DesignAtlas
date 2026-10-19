"""
Creates the blueprints that will serve the frontend app.
"""


from __future__ import annotations

# Use postponed evaluation so forward references in type hints are stored as strings
# and do not require imports to be resolved at module import time.

from pathlib import Path

from flask import Blueprint, current_app, send_from_directory
from backend.config import FRONTEND_DIST

frontend_bp = Blueprint("frontend", __name__)


@frontend_bp.route("/")
def home():
    return _serve_index_or_fallback()


@frontend_bp.route("/loader")
@frontend_bp.route("/preview")
def react_single_segment_route():
    if (FRONTEND_DIST / "index.html").exists():
        return send_from_directory(FRONTEND_DIST, "index.html")

    return {"error": "Frontend build not found"}, 404


def _serve_index_or_fallback():
    if (FRONTEND_DIST / "index.html").exists():
        return send_from_directory(FRONTEND_DIST, "index.html")

    return "Hello, This is the Design Atlas Flask App."


@frontend_bp.route("/assets/<path:filename>")
def assets(filename):
    frontend_asset = FRONTEND_DIST / "assets" / filename
    if frontend_asset.exists() and frontend_asset.is_file():
        return send_from_directory(FRONTEND_DIST / "assets", filename)

    asset_root = Path(current_app.config["ASSET_ROOT"])
    asset_path = asset_root / filename
    if asset_path.exists() and asset_path.is_file():
        return send_from_directory(asset_root, filename)

    return {"error": "Asset not found"}, 404


@frontend_bp.route("/preview-assets/<preview_id>/<path:filename>")
def preview_assets(preview_id, filename):
    preview_root = Path(current_app.config["PREVIEW_ASSETS_ROOT"]) / preview_id
    asset_path = preview_root / filename
    if asset_path.exists() and asset_path.is_file():
        return send_from_directory(preview_root, filename)

    return {"error": "Preview asset not found"}, 404


@frontend_bp.route("/<path:path>")
def frontend(path):
    requested = FRONTEND_DIST / path

    if requested.exists() and requested.is_file():
        return send_from_directory(FRONTEND_DIST, path)

    if (FRONTEND_DIST / "index.html").exists():
        return send_from_directory(FRONTEND_DIST, "index.html")

    return {"error": "Frontend build not found"}, 404
