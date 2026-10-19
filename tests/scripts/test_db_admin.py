import json
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, insert, select


REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.models import Category

DB_ADMIN = REPO_ROOT / "scripts" / "db_admin.py"
CREATE_MESSAGE = "Create is not available in this CLI; new records should be added through application code."


def _run_db_admin(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(DB_ADMIN), *args],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def test_create_action_is_explicitly_unavailable():
    result = _run_db_admin("create")

    assert result.returncode == 0
    assert CREATE_MESSAGE in result.stdout


def test_local_update_changes_one_row_and_writes_audit_log(tmp_path):
    database_path = tmp_path / "admin.sqlite3"
    log_root = tmp_path / "logs"
    engine = create_engine("sqlite:///" + database_path.as_posix())
    Category.__table__.create(engine)

    with engine.begin() as connection:
        connection.execute(insert(Category.__table__).values(category_id=1, name="Original"))

    result = _run_db_admin(
        "--database-path",
        str(database_path),
        "--log-root",
        str(log_root),
        "--yes",
        "update",
        "--table",
        "category",
        "--pk",
        "category_id=1",
        "--set",
        "name=Corrected",
    )

    assert result.returncode == 0, result.stderr + result.stdout
    assert "Updated one row." in result.stdout

    with engine.begin() as connection:
        row = connection.execute(select(Category.__table__)).one()._mapping

    assert row["name"] == "Corrected"

    audit_path = log_root / "db_admin_audit.jsonl"
    records = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
    assert records[-1]["environment"] == "development"
    assert records[-1]["table"] == "category"
    assert records[-1]["action"] == "update"
    assert records[-1]["primaryKey"] == {"category_id": 1}
    assert records[-1]["before"]["name"] == "Original"
    assert records[-1]["after"]["name"] == "Corrected"
