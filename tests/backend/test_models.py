"""Tests for the current SQLAlchemy schema and core relationships."""

from sqlalchemy import inspect

from backend.extensions import db
from backend.models import (
    Block,
    Category,
    Image,
    Project,
    Task,
    Text,
    User,
    UserTask,
    Video,
    Visibility,
)


def test_create_app_creates_expected_tables(app):
    """App startup should create all currently declared model tables."""

    with app.app_context():
        tables = set(inspect(db.engine).get_table_names())

    assert {
        "category",
        "visibility",
        "project",
        "task",
        "user",
        "user_task",
        "block",
        "text",
        "image",
        "video",
    }.issubset(tables)


def test_task_composite_key_and_task_id(app):
    """Tasks should be retrievable by (project_id, task_no) and expose task_id."""

    with app.app_context():
        category = Category(name="Knowledge")
        visibility = Visibility(name="Internal")
        project = Project(project_id="0888", name="Design Atlas", year=2026)
        task = Task(
            project=project,
            category=category,
            visibility=visibility,
            task_no=0,
            task_year=2026,
            name="Component Based Shelters",
            link=None,
        )

        db.session.add_all([category, visibility, project, task])
        db.session.commit()

        stored = db.session.get(Task, ("0888", 0))

        assert stored is not None
        assert stored.task_id == "0888-0"
        assert stored.project.name == "Design Atlas"
        assert stored.category.name == "Knowledge"
        assert stored.visibility.name == "Internal"


def test_project_delete_cascades_to_tasks(app):
    """Deleting a project should delete its child tasks through the relationship."""

    with app.app_context():
        category = Category(name="Knowledge")
        visibility = Visibility(name="Internal")
        project = Project(project_id="0888", name="Design Atlas", year=2026)
        task = Task(
            project=project,
            category=category,
            visibility=visibility,
            task_no=0,
            task_year=2026,
            name="Task",
            link=None,
        )

        db.session.add_all([category, visibility, project, task])
        db.session.commit()

        db.session.delete(project)
        db.session.commit()

        stored_task = db.session.get(Task, ("0888", 0))

        assert stored_task is None


def test_block_children_relationships(app):
    """Blocks should own ordered child text, image, and video records."""

    with app.app_context():
        category = Category(name="Knowledge")
        visibility = Visibility(name="Internal")
        project = Project(project_id="0888", name="Design Atlas", year=2026)
        task = Task(
            project=project,
            category=category,
            visibility=visibility,
            task_no=0,
            task_year=2026,
            name="Task",
            link=None,
        )
        block = Block(task=task, block_no=0, block_type="single-text")
        text = Text(block=block, text_no=0, content="Hello")
        image = Image(block=block, image_no="a", filename="00a.webp", caption="Image")
        video = Video(block=block, video_no=0, filename="00a.mp4", caption="Video")

        db.session.add_all([category, visibility, project, task, block, text, image, video])
        db.session.commit()

        stored = db.session.get(Block, ("0888", 0, 0))

        assert stored is not None
        assert stored.task.name == "Task"
        assert [item.content for item in stored.texts] == ["Hello"]
        assert [item.filename for item in stored.images] == ["00a.webp"]
        assert [item.filename for item in stored.videos] == ["00a.mp4"]


def test_user_task_join_model(app):
    """UserTask should join users to tasks through the composite task key."""

    with app.app_context():
        category = Category(name="Knowledge")
        visibility = Visibility(name="Internal")
        project = Project(project_id="0888", name="Design Atlas", year=2026)
        task = Task(
            project=project,
            category=category,
            visibility=visibility,
            task_no=0,
            task_year=2026,
            name="Task",
            link=None,
        )
        user = User(user_id=1, name="Sam", surname="Navarro", portrait="sam.webp")
        user_task = UserTask(user=user, task=task)

        db.session.add_all([category, visibility, project, task, user, user_task])
        db.session.commit()

        stored = db.session.get(UserTask, (1, "0888", 0))

        assert stored is not None
        assert stored.user.name == "Sam"
        assert stored.task.name == "Task"
