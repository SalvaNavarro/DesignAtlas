import json
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, insert, select


REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.models import User

SYNC_SCRIPT = REPO_ROOT / "scripts" / "sync_team_users.py"


def _run_sync(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), *args],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def _write_team_json(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "team_members": [
                    {"name": "Sam", "surname": "Navarro", "portrait": "sam_new.jpg", "active": False},
                    {"name": "Irene", "surname": "Gallou", "portrait": "irene.jpg", "active": True},
                ]
            }
        ),
        encoding="utf-8",
    )


def _create_user_db(path: Path):
    engine = create_engine("sqlite:///" + path.as_posix())
    User.__table__.create(engine)
    with engine.begin() as connection:
        connection.execute(
            insert(User.__table__),
            [
                {"user_id": 1, "name": "Sam", "surname": "Navarro", "portrait": "sam_old.jpg", "active": True},
                {"user_id": 2, "name": "Extra", "surname": "Person", "portrait": "extra.jpg", "active": True},
            ],
        )
    return engine


def _users(engine):
    with engine.begin() as connection:
        rows = [dict(row._mapping) for row in connection.execute(select(User.__table__).order_by(User.user_id.asc())).all()]
    return [
        {key: row[key] for key in ("user_id", "name", "surname", "portrait", "active")}
        for row in rows
    ]


def test_team_user_sync_dry_run_reports_changes_without_mutating(tmp_path):
    database_path = tmp_path / "users.sqlite3"
    team_json = tmp_path / "team.json"
    engine = _create_user_db(database_path)
    _write_team_json(team_json)

    result = _run_sync("--database-path", str(database_path), "--team-json", str(team_json))

    assert result.returncode == 0, result.stderr + result.stdout
    assert "Team user sync plan (DRY-RUN)" in result.stdout
    assert "Users to insert: 1" in result.stdout
    assert "Users to update: 1" in result.stdout
    assert "Extra DB users left untouched: 1" in result.stdout
    assert _users(engine) == [
        {"user_id": 1, "name": "Sam", "surname": "Navarro", "portrait": "sam_old.jpg", "active": True},
        {"user_id": 2, "name": "Extra", "surname": "Person", "portrait": "extra.jpg", "active": True},
    ]


def test_team_user_sync_apply_inserts_updates_and_audits(tmp_path):
    database_path = tmp_path / "users.sqlite3"
    team_json = tmp_path / "team.json"
    log_root = tmp_path / "logs"
    engine = _create_user_db(database_path)
    _write_team_json(team_json)

    result = _run_sync(
        "--database-path",
        str(database_path),
        "--team-json",
        str(team_json),
        "--log-root",
        str(log_root),
        "--apply",
    )

    assert result.returncode == 0, result.stderr + result.stdout
    assert "Team user sync plan (APPLY)" in result.stdout
    assert "Team user sync applied." in result.stdout

    users = _users(engine)
    assert users[0] == {"user_id": 1, "name": "Sam", "surname": "Navarro", "portrait": "sam_new.jpg", "active": False}
    assert users[1] == {"user_id": 2, "name": "Extra", "surname": "Person", "portrait": "extra.jpg", "active": True}
    assert users[2]["name"] == "Irene"
    assert users[2]["surname"] == "Gallou"
    assert users[2]["portrait"] == "irene.jpg"
    assert users[2]["active"] is True

    audit_path = log_root / "team_user_sync_audit.jsonl"
    records = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
    assert records[-1]["environment"] == "development"
    assert records[-1]["inserted"] == [{"name": "Irene", "surname": "Gallou", "portrait": "irene.jpg", "active": True}]
    assert records[-1]["updated"][0]["user_id"] == 1
    assert records[-1]["updated"][0]["after"] == {"active": False, "portrait": "sam_new.jpg"}
    assert records[-1]["extraDatabaseUsers"][0]["name"] == "Extra"
