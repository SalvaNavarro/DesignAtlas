"""Tests for Flask routes that serve the built React frontend."""


def test_home_returns_fallback_message_when_frontend_build_is_missing(app_with_frontend_dist, tmp_path):
    """Local/backend-only runs should still show a simple Flask fallback page."""

    app = app_with_frontend_dist(tmp_path / "missing-dist")
    client = app.test_client()

    response = client.get("/")

    assert response.status_code == 200
    assert b"Hello, This is the Design Atlas Flask App." in response.data


def test_unknown_frontend_route_returns_404_when_frontend_build_is_missing(app_with_frontend_dist, tmp_path):
    """Without a frontend build, unknown frontend routes should fail clearly."""

    app = app_with_frontend_dist(tmp_path / "missing-dist")
    client = app.test_client()

    response = client.get("/missing-page")

    assert response.status_code == 404
    assert response.get_json() == {"error": "Frontend build not found"}


def test_home_serves_vite_index_when_frontend_build_exists(app_with_frontend_dist, tmp_path):
    """In production-style mode, / should serve the Vite index.html file."""

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>Test Vite App</title>", encoding="utf-8")
    app = app_with_frontend_dist(dist)
    client = app.test_client()

    response = client.get("/")

    assert response.status_code == 200
    assert b"Test Vite App" in response.data


def test_frontend_route_serves_static_file_when_present(app_with_frontend_dist, tmp_path):
    """Built frontend assets should be served from frontend/dist."""

    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (assets / "app.js").write_text("console.log('ok')", encoding="utf-8")
    app = app_with_frontend_dist(dist)
    client = app.test_client()

    response = client.get("/assets/app.js")

    assert response.status_code == 200
    assert b"console.log('ok')" in response.data


def test_loader_and_preview_routes_serve_vite_index_when_frontend_build_exists(
    app_with_frontend_dist,
    tmp_path,
):
    """React-owned loader routes should resolve through the built frontend."""

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>Design Atlas</title>", encoding="utf-8")
    app = app_with_frontend_dist(dist)
    client = app.test_client()

    loader_response = client.get("/loader")
    preview_response = client.get("/preview")

    assert loader_response.status_code == 200
    assert b"Design Atlas" in loader_response.data
    assert preview_response.status_code == 200
    assert b"Design Atlas" in preview_response.data


def test_task_deep_link_serves_built_frontend(app_with_frontend_dist, tmp_path):
    """New tabs and refreshes request the task URL directly from Flask."""
    dist = tmp_path / "dist"
    dist.mkdir()
    html = "<!doctype html><title>Task frontend</title>"
    (dist / "index.html").write_text(html, encoding="utf-8")
    app = app_with_frontend_dist(dist)

    response = app.test_client().get("/tasks/9999/0")

    assert response.status_code == 200
    assert response.get_data(as_text=True) == html


def test_root_static_file_still_served_by_frontend_blueprint(app_with_frontend_dist, tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "favicon.svg").write_text("<svg></svg>", encoding="utf-8")
    app = app_with_frontend_dist(dist)

    response = app.test_client().get("/favicon.svg")

    assert response.status_code == 200
    assert response.data == b"<svg></svg>"
