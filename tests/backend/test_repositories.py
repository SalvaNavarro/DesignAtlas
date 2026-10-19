"""Tests for repository helpers that depend on Flask runtime configuration."""

from pathlib import Path

from backend.extensions import db
from backend.models import Category, Project, Task, Visibility
from backend.repositories import _get_parent_folder, generate_path


def test_get_parent_folder_uses_preview_assets_root(app, tmp_path):
    """Preview mode should resolve to the configured preview asset folder."""

    with app.app_context():
        assert _get_parent_folder("preview") == Path(tmp_path / "preview_assets")


def test_get_parent_folder_uses_asset_root_for_default_mode(app, tmp_path):
    """Default path resolution should use the configured asset root."""

    with app.app_context():
        assert _get_parent_folder("production") == Path(tmp_path / "assets")


def test_generate_path_for_project_uses_configured_asset_root(app, tmp_path):
    """Project paths should be rooted under the configured asset root."""

    with app.app_context():
        project = Project(project_id="0888", name="Design Atlas Project", year=2026)

        expected = tmp_path / "assets" / "0888_Design_Atlas_Project"

        assert generate_path(project) == expected


def test_generate_path_for_task_uses_configured_preview_root(app, tmp_path):
    """Preview task paths should be rooted under the configured preview folder."""

    with app.app_context():
        category = Category(name="Knowledge")
        visibility = Visibility(name="Internal")
        project = Project(project_id="0888", name="Design Atlas", year=2026)
        task = Task(
            project=project,
            category=category,
            visibility=visibility,
            task_no=3,
            task_year=2026,
            name="Preview Task",
            link=None,
        )

        db.session.add_all([category, visibility, project, task])
        db.session.commit()

        expected = tmp_path / "preview_assets" / "0888_Design_Atlas" / "003_Preview_Task"

        assert generate_path(task, mode="preview") == expected
