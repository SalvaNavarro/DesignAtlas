"""The normal seed workflow populates the demo through the real loader API."""
import json
from pathlib import Path
import pytest
from backend.extensions import db
from backend.models import Category, Image, Project, Task, User, UserTask, Visibility
from devtools.db_populate.db_util import seed_files
from devtools.db_populate.run_loader_web import CONTENT_ROOT, load_data, populate


@pytest.mark.parametrize("slug,code,category", [
    ("villa_cala", "DEMO0001", "Residential"),
    ("reed_house", "DEMO0002", "Residential"),
    ("dune_retreat", "DEMO0003", "Hospitality"),
])
def test_layouts_use_actual_seeded_person(app, client, slug, code, category):
    db.session.add_all([
        Category(category_id=21, name=category),
        Visibility(visibility_id=1, name="Public"),
        User(user_id=42, name="Salva", surname="Navarro", portrait="salva_navarro.jpg"),
    ])
    db.session.commit()
    with seed_files():
        response = client.post("/api/tasks", data=load_data(CONTENT_ROOT / slug / (slug + ".py")),
                               content_type="multipart/form-data",
                               headers={"X-Loader-Password": app.config["LOADER_PASSWORD"]})
    assert response.status_code == 201, response.get_json()
    task = db.session.get(Task, (code, 0))
    assert task.enable_rag is False
    assert task.category_id == 21
    assert {link.user_id for link in task.user_tasks} == {42}
    assert db.session.query(Image).count() == 5
    for path in app.config["ASSET_ROOT"].rglob("*.webp"):
        assert client.get("/assets/" + path.relative_to(app.config["ASSET_ROOT"]).as_posix()).status_code == 200


def test_full_standard_seed_retains_rag_identity(app):
    app.config.update(RAG_ENVIRONMENT="development", RAG_INDEX_WRITER_ENABLED=False)
    populate(app)
    assert db.session.query(Project).count() == 16
    assert db.session.query(Task).count() == 16
    assert db.session.query(Image).count() == 76
    assert db.session.query(User).count() == 1
    user = db.session.query(User).one()
    assert {link.user_id for link in db.session.query(UserTask)} == {user.user_id}
    assert [(t.project_id, t.task_no) for t in db.session.query(Task).filter_by(enable_rag=True)] == [("9999", 0)]
    from backend.services.rag.environment import retrieval_task
    assert retrieval_task() == ("9999", 0)
    state = json.loads(Path(app.config["RAG_TESTER_STATE_PATH"]).read_text(encoding="utf-8"))
    assert Path(state["database"]).is_file()
    assert (app.config["ASSET_ROOT"] / state["asset_directory"] / "thumbnail.webp").is_file()


def test_standard_seed_refuses_production_before_reset(app, monkeypatch):
    db.session.add(Project(project_id="KEEP", name="Keep", year=2026, confidential=False))
    db.session.commit()
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(RuntimeError, match="development/testing"):
        populate(app)
    assert db.session.get(Project, "KEEP") is not None
