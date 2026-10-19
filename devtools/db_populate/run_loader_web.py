"""Seed the configured local database through the same multipart API as the UI."""
import importlib.util
import json
from pathlib import Path
from sqlalchemy.engine import make_url

from backend import create_app
from devtools.seeds import assert_dev_only, seed_db
from devtools.db_populate.db_util import seed_files

CONTENT_ROOT = Path(__file__).resolve().parent


def project_modules():
    """Each content directory owns one matching Python metadata file."""
    return sorted(CONTENT_ROOT.glob("*/*.py"))


def load_data(path):
    spec = importlib.util.spec_from_file_location("seed_" + path.parent.name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f"Cannot load seed metadata: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.data


def populate(app):
    assert_dev_only()
    paths = project_modules()
    if not paths or any(p.stem != p.parent.name for p in paths):
        raise ValueError("Each project folder must contain a matching Python file.")
    state_path = Path(app.config["RAG_TESTER_STATE_PATH"])
    if state_path.with_suffix(".lock").exists():
        raise RuntimeError("A RAG Tester import is in progress; finish it before seeding.")
    seed_db(app)
    with app.app_context(), app.test_client() as client:
        for path in paths:
            with seed_files():
                response = client.post(
                    "/api/tasks", data=load_data(path),
                    content_type="multipart/form-data",
                    headers={"X-Loader-Password": app.config["LOADER_PASSWORD"]},
                )
                if response.status_code != 201:
                    raise RuntimeError(f"Seed failed for {path.parent.name}: {response.status_code} {response.get_json()}")
                print(f"Seeded {path.parent.name}")
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state = {
        "version": 1, "project_id": "9999", "task_no": 0,
        "database": str(Path(make_url(app.config["SQLALCHEMY_DATABASE_URI"]).database).resolve()),
        "asset_directory": "9999_Development/000_RAG_Tester",
    }
    pending = state_path.with_suffix(".pending")
    pending.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    pending.replace(state_path)
    print(f"Seeded {len(paths)} Design Atlas tasks successfully.")


if __name__ == "__main__":
    populate(create_app())
