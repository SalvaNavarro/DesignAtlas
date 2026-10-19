"""
Seed/reset routines with explicit dev-only protection.
"""

import shutil
from pathlib import Path
import json
import os

from backend import create_app
from backend.extensions import db

from backend.repositories import (
    reset_db, 
    get_model, 
    list_models, 
    update_model,
    delete_model,
    create_category,
    create_visibility,
    create_task,
    create_project, 
    create_user,
    create_user_task,
    create_text,
    create_image,
    create_video
)


def assert_dev_only():
    """Block seed/reset operations unless APP_ENV is development or testing.

    APP_ENV is expected to be a temporary environment variable set by the
    Makefile or test runner. This keeps destructive seed/reset behavior from
    running accidentally against production configuration.
    """

    if os.environ.get("APP_ENV") not in {"development", "testing"}:
        raise RuntimeError("seed_db is only allowed in development/testing.")


def seed_db(app=None) -> None:
    """Reset and populate the development/test database with base seed data."""

    assert_dev_only()
    
    app = app or create_app()

    with app.app_context():
        reset_db()
        seed_categories()
        seed_visibilities()
        seed_users()
            

def seed_tasks() -> None:
    """Create sample task records.

    This is currently a placeholder and should be completed once the task seed
    data contract is finalized.
    """

    create_task(
        project_id="0000",
        visibility_id=1,
        category_id=1,
        task_year=2026,
        name="Test task"
    )

def seed_categories() -> None:
    """Create category rows from the capabilities seed JSON file."""

    for capability in _get_capabilities():
        create_category(capability)


def seed_visibilities() -> None:
    """Create visibility rows from the visibility seed JSON file."""

    for visibility in _get_visibilities():
        create_visibility(visibility)

def seed_users() -> None:
    """Create user rows from the team seed JSON file."""

    users = _get_user_details()

    for user in users:

        create_user(
            name=user["name"],
            surname=user["surname"],
            portrait=user["portrait"]
        )

def seed_user_tasks() -> None:
    """Create user-task join rows once task/user seed data exists."""

    pass


def seed_texts() -> None:
    """Create text block seed rows once content seed data exists."""

    pass


def seed_images() -> None:
    """Create image block seed rows once content seed data exists."""

    pass


def _get_user_details() -> list[dict]:
    """Read team member seed data from backend/team.json."""

    users: list[dict] = []

    team_json_path = Path(__file__).parent.parent / "backend" / "team.json"
    if team_json_path.exists():
        with open(team_json_path, "r", encoding="utf-8") as f:
            users_data = json.load(f)
    
        for user in users_data["team_members"]:
            user_info = {
                "name": user.get("name"),
                "surname": user.get("surname"),
                "portrait": user.get("portrait"),
                "active": user.get("active", True)
            }
            users.append(user_info)

    return users

def _get_capabilities() -> list[str]:
    """Read capability/category seed names from backend/capabilities.json."""

    categories: list[str] = []

    capabilities_json_path = Path(__file__).parent.parent / "backend" / "capabilities.json"
    if capabilities_json_path.exists():
        with open(capabilities_json_path, "r", encoding="utf-8") as f:
             capabilities = json.load(f)
    
        for capability in capabilities["capabilities"]:
            categories.append(capability)

    return categories


def _get_visibilities() -> list[str]:
    """Read visibility seed names from backend/visibility.json."""

    visibilities: list[str] = []

    visibility_json_path = Path(__file__).parent.parent / "backend" / "visibility.json"
    if visibility_json_path.exists():
        with open(visibility_json_path, "r", encoding="utf-8") as f:
             visibilities_data = json.load(f)
   
        for visibility in visibilities_data["visibility"]:
            visibilities.append(visibility)

    return visibilities

if __name__ == "__main__":
    app = create_app()
    seed_db(app)
