"""Tests for small backend API endpoints."""

from backend.extensions import db
from backend.models import Block, Category, Project, Task, Text, Visibility


def test_health_endpoint_returns_ok(client):
    """The health endpoint should provide a fast readiness smoke check."""

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_task_detail_content_includes_block_number(app, client):
    """Task detail content should expose blockNo for frontend rendering keys."""

    with app.app_context():
        category = Category(category_id=1, name="Knowledge")
        visibility = Visibility(visibility_id=1, name="Internal")
        project = Project(project_id="0888", name="Design Atlas", year=2026)
        task = Task(
            project=project,
            task_no=0,
            task_year=2026,
            name="Component Based Shelters",
            category=category,
            visibility=visibility,
        )
        block = Block(task=task, block_no=3, block_type="single-text")
        text = Text(block=block, text_no=0, content="Hello world")
        db.session.add_all([category, visibility, project, task, block, text])
        db.session.commit()

    response = client.get("/api/tasks/0888/0")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["content"][0]["blockNo"] == 3
    assert payload["content"][0]["type"] == "single-text"
    assert payload["thumbnailUrl"] == "/assets/0888_Design_Atlas/000_Component_Based_Shelters/thumbnail.webp"


def test_task_detail_external_only_task_returns_link_and_empty_content(app, client):
    """External-only tasks should expose their link without pretending local content exists."""

    with app.app_context():
        category = Category(category_id=1, name="Knowledge")
        visibility = Visibility(visibility_id=1, name="Internal")
        project = Project(project_id="0888", name="Design Atlas", year=2026)
        task = Task(
            project=project,
            task_no=1,
            task_year=2026,
            name="Lunar Habitation",
            link=" https://example.com/projects/sample ",
            category=category,
            visibility=visibility,
        )
        db.session.add_all([category, visibility, project, task])
        db.session.commit()

    response = client.get("/api/tasks/0888/1")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["content"] == []
    assert payload["hasLocalContent"] is False
    assert payload["externalLink"] == "https://example.com/projects/sample"


def test_task_detail_missing_task_returns_404(client):
    """Missing task detail requests should remain a clean JSON 404."""

    response = client.get("/api/tasks/missing/99")

    assert response.status_code == 404
    assert response.get_json()["error"] == "not_found"


def test_tasks_endpoint_without_pagination_keeps_existing_shape(app, client):
    """Unpaginated task listing should remain backward-compatible."""

    with app.app_context():
        category, visibility = _add_task_dependencies()
        project = Project(project_id="0888", name="Design Atlas", year=2026)
        db.session.add(project)
        db.session.add(Task(
            project=project,
            task_no=0,
            task_year=2026,
            name="Component Based Shelters",
            category=category,
            visibility=visibility,
        ))
        db.session.commit()

    response = client.get("/api/tasks")

    assert response.status_code == 200
    payload = response.get_json()
    assert sorted(payload.keys()) == ["tasks"]
    assert [task["name"] for task in payload["tasks"]] == ["Component Based Shelters"]


def test_tasks_endpoint_returns_paginated_task_page(app, client):
    """Paginated task listing should return a Task Page with stable editorial ordering."""

    with app.app_context():
        category, visibility = _add_task_dependencies()
        alpha = Project(project_id="0888", name="Alpha", year=2026)
        beta = Project(project_id="0777", name="Beta", year=2025)
        db.session.add_all([alpha, beta])
        db.session.add_all([
            Task(project=alpha, task_no=2, task_year=2024, name="Older Alpha", category=category, visibility=visibility),
            Task(project=beta, task_no=1, task_year=2026, name="Newer Beta", category=category, visibility=visibility),
            Task(project=alpha, task_no=1, task_year=2026, name="Newer Alpha", category=category, visibility=visibility),
            Task(project=beta, task_no=2, task_year=2025, name="Middle Beta", category=category, visibility=visibility),
        ])
        db.session.commit()

    response = client.get("/api/tasks?limit=2&offset=1")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["total"] == 4
    assert payload["limit"] == 2
    assert payload["offset"] == 1
    assert payload["hasMore"] is True
    assert [task["name"] for task in payload["tasks"]] == ["Newer Alpha", "Middle Beta"]


def test_tasks_endpoint_rejects_invalid_pagination_params(client):
    """Invalid pagination parameters should return a clear validation error."""

    for query_string in ("limit=banana", "limit=-1", "offset=banana", "offset=-1"):
        response = client.get(f"/api/tasks?{query_string}")

        assert response.status_code == 400
        payload = response.get_json()
        assert payload["error"] == "validation_error"
        assert "pagination" in payload["message"].lower()


def test_tasks_endpoint_clamps_large_limit_and_allows_empty_page(app, client):
    """Large limits should be clamped and offsets beyond the end should be normal empty pages."""

    with app.app_context():
        category, visibility = _add_task_dependencies()
        project = Project(project_id="0888", name="Design Atlas", year=2026)
        db.session.add(project)
        db.session.add(Task(
            project=project,
            task_no=0,
            task_year=2026,
            name="Component Based Shelters",
            category=category,
            visibility=visibility,
        ))
        db.session.commit()

    response = client.get("/api/tasks?limit=9999&offset=99")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["tasks"] == []
    assert payload["total"] == 1
    assert payload["limit"] == 48
    assert payload["offset"] == 99
    assert payload["hasMore"] is False


def test_tasks_endpoint_excludes_deleted_tasks_from_task_pages(app, client):
    """Task Pages should include only visible Production Tasks."""

    from datetime import datetime, timezone

    with app.app_context():
        category, visibility = _add_task_dependencies()
        project = Project(project_id="0888", name="Design Atlas", year=2026)
        db.session.add(project)
        db.session.add_all([
            Task(project=project, task_no=0, task_year=2026, name="Visible Task", category=category, visibility=visibility),
            Task(
                project=project,
                task_no=1,
                task_year=2026,
                name="Deleted Task",
                deleted_at=datetime.now(timezone.utc),
                category=category,
                visibility=visibility,
            ),
        ])
        db.session.commit()

    response = client.get("/api/tasks?limit=24&offset=0")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["total"] == 1
    assert [task["name"] for task in payload["tasks"]] == ["Visible Task"]


def test_categories_endpoint_returns_alphabetical_public_categories(app, client):
    """The homepage can populate its public category filter without loader credentials."""

    with app.app_context():
        db.session.add_all([
            Category(category_id=2, name="Research"),
            Category(category_id=1, name="Knowledge"),
        ])
        db.session.commit()

    response = client.get("/api/categories")

    assert response.status_code == 200
    assert response.get_json() == {
        "categories": [
            {"categoryId": 1, "name": "Knowledge"},
            {"categoryId": 2, "name": "Research"},
        ]
    }


def test_tasks_endpoint_filters_paginated_task_pages_by_category(app, client):
    """Homepage category filtering should count and return only matching Production Tasks."""

    with app.app_context():
        visibility = Visibility(visibility_id=1, name="Internal")
        knowledge = Category(category_id=1, name="Knowledge")
        research = Category(category_id=2, name="Research")
        project = Project(project_id="0888", name="Design Atlas", year=2026)
        db.session.add_all([visibility, knowledge, research, project])
        db.session.add_all([
            Task(project=project, task_no=1, task_year=2026, name="Knowledge Task", category=knowledge, visibility=visibility),
            Task(project=project, task_no=2, task_year=2026, name="Research Task", category=research, visibility=visibility),
        ])
        db.session.commit()

    response = client.get("/api/tasks?limit=24&offset=0&category_id=2")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["total"] == 1
    assert payload["hasMore"] is False
    assert [task["name"] for task in payload["tasks"]] == ["Research Task"]


def test_tasks_endpoint_rejects_invalid_category_filter(client):
    """Category filters share the clear integer validation used by pagination."""

    response = client.get("/api/tasks?limit=24&offset=0&category_id=banana")

    assert response.status_code == 400
    payload = response.get_json()
    assert payload["error"] == "validation_error"
    assert "category_id" in payload["message"]

def _add_task_dependencies():
    category = Category(category_id=1, name="Knowledge")
    visibility = Visibility(visibility_id=1, name="Internal")
    db.session.add_all([category, visibility])
    return category, visibility
