from __future__ import annotations

import argparse
import getpass
import json
import os
import socket
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import Table, create_engine, insert, select, update

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.models import User  # noqa: E402

USER_TABLE: Table = User.__table__


@dataclass(frozen=True)
class TeamUser:
    name: str
    surname: str
    portrait: str
    active: bool

    @property
    def key(self) -> tuple[str, str]:
        return (self.name, self.surname)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sync the user table from backend/team.json.")
    parser.add_argument("--environment", choices=("local", "development", "production"), default=os.environ.get("APP_ENV", "development"))
    parser.add_argument("--database-path", default=os.environ.get("DATABASE_PATH"))
    parser.add_argument("--team-json", default=str(REPO_ROOT / "backend" / "team.json"))
    parser.add_argument("--log-root", default=os.environ.get("LOG_ROOT"))
    parser.add_argument("--backup-script")
    parser.add_argument("--backup-retention-days", type=int, default=0)
    parser.add_argument("--target-folder")
    parser.add_argument("--sites-root", default=r"C:\inetpub\sites")
    parser.add_argument("--apply", action="store_true", help="Apply the planned insert/update operations. Defaults to dry-run.")
    return parser.parse_args()


def resolve_database_path(args: argparse.Namespace) -> Path:
    if args.database_path:
        return Path(args.database_path)
    return REPO_ROOT / "local.sqlite3"


def resolve_log_root(args: argparse.Namespace) -> Path:
    if args.log_root:
        return Path(args.log_root)
    db_path = resolve_database_path(args)
    if db_path.parent.name == "data":
        return db_path.parent.parent / "logs"
    return REPO_ROOT / "shared" / "logs"


def connect(database_path: Path):
    if not database_path.exists():
        raise SystemExit(f"Database was not found: {database_path}")
    return create_engine("sqlite:///" + database_path.as_posix())


def load_team_users(path: Path) -> list[TeamUser]:
    if not path.exists():
        raise ValueError(f"team.json was not found: {path}")

    data = json.loads(path.read_text(encoding="utf-8"))
    raw_members = data.get("team_members")
    if not isinstance(raw_members, list):
        raise ValueError("team.json must contain a team_members array.")

    users: list[TeamUser] = []
    seen: set[tuple[str, str]] = set()
    for index, member in enumerate(raw_members, start=1):
        if not isinstance(member, dict):
            raise ValueError(f"team_members[{index}] must be an object.")
        name = str(member.get("name") or "").strip()
        surname = str(member.get("surname") or "").strip()
        portrait = str(member.get("portrait") or "").strip()
        active = bool(member.get("active", True))
        if not name or not surname or not portrait:
            raise ValueError(f"team_members[{index}] requires non-empty name, surname, and portrait.")
        user = TeamUser(name=name, surname=surname, portrait=portrait, active=active)
        if user.key in seen:
            raise ValueError(f"Duplicate team member in team.json: {name} {surname}")
        seen.add(user.key)
        users.append(user)

    return users


def row_to_dict(row: Any) -> dict[str, Any]:
    return dict(row._mapping)


def fetch_db_users(connection) -> list[dict[str, Any]]:
    rows = connection.execute(select(USER_TABLE).order_by(USER_TABLE.c.user_id.asc())).all()
    return [row_to_dict(row) for row in rows]


def build_plan(team_users: list[TeamUser], db_users: list[dict[str, Any]]) -> dict[str, Any]:
    db_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    duplicate_db_keys: list[tuple[str, str]] = []
    for user in db_users:
        key = (str(user["name"]), str(user["surname"]))
        if key in db_by_key:
            duplicate_db_keys.append(key)
        db_by_key[key] = user

    if duplicate_db_keys:
        formatted = ", ".join(f"{name} {surname}" for name, surname in duplicate_db_keys)
        raise ValueError("Duplicate existing database users prevent safe matching: " + formatted)

    inserts: list[dict[str, Any]] = []
    updates: list[dict[str, Any]] = []
    matched_keys: set[tuple[str, str]] = set()

    for team_user in team_users:
        existing = db_by_key.get(team_user.key)
        if existing is None:
            inserts.append({"name": team_user.name, "surname": team_user.surname, "portrait": team_user.portrait, "active": team_user.active})
            continue

        matched_keys.add(team_user.key)
        changes: dict[str, Any] = {}
        before: dict[str, Any] = {}
        if existing.get("portrait") != team_user.portrait:
            before["portrait"] = existing.get("portrait")
            changes["portrait"] = team_user.portrait
        if bool(existing.get("active")) != team_user.active:
            before["active"] = bool(existing.get("active"))
            changes["active"] = team_user.active
        if changes:
            updates.append(
                {
                    "user_id": existing["user_id"],
                    "name": team_user.name,
                    "surname": team_user.surname,
                    "before": before,
                    "after": changes,
                }
            )

    extras = [user for user in db_users if (str(user["name"]), str(user["surname"])) not in {member.key for member in team_users}]

    return {"inserts": inserts, "updates": updates, "extras": extras, "matched": len(matched_keys)}


def print_plan(plan: dict[str, Any], apply: bool) -> None:
    mode = "APPLY" if apply else "DRY-RUN"
    print(f"Team user sync plan ({mode})")
    print(f"Matched users: {plan['matched']}")
    print(f"Users to insert: {len(plan['inserts'])}")
    for item in plan["inserts"]:
        print(f"  INSERT {item['name']} {item['surname']} portrait={item['portrait']} active={item['active']}")
    print(f"Users to update: {len(plan['updates'])}")
    for item in plan["updates"]:
        changes = ", ".join(f"{name}={item['before'][name]} -> {value}" for name, value in item["after"].items())
        print(f"  UPDATE user_id={item['user_id']} {item['name']} {item['surname']} {changes}")
    print(f"Extra DB users left untouched: {len(plan['extras'])}")
    for item in plan["extras"]:
        print(f"  EXTRA user_id={item['user_id']} {item['name']} {item['surname']} portrait={item['portrait']}")
    if not apply:
        print("No database changes were made. Re-run with --apply to apply inserts and updates.")


def has_changes(plan: dict[str, Any]) -> bool:
    return bool(plan["inserts"] or plan["updates"])


def run_backup(args: argparse.Namespace) -> None:
    if args.environment != "production":
        return
    if not args.backup_script:
        raise RuntimeError("Production apply requires --backup-script.")
    script_path = Path(args.backup_script)
    if not script_path.exists():
        raise RuntimeError(f"Backup script was not found: {script_path}")
    if not args.target_folder:
        raise RuntimeError("Production apply requires --target-folder for backup.")
    if args.backup_retention_days < 1:
        raise RuntimeError("Production apply requires --backup-retention-days for backup retention.")
    command = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script_path),
        "-Environment",
        args.environment,
        "-TargetFolder",
        args.target_folder,
        "-SitesRoot",
        args.sites_root,
        "-RetentionDays",
        str(args.backup_retention_days),
    ]
    print("Creating production backup before team user sync...")
    subprocess.run(command, check=True)


def apply_plan(connection, plan: dict[str, Any]) -> None:
    for item in plan["inserts"]:
        connection.execute(insert(USER_TABLE).values(**item))
    for item in plan["updates"]:
        connection.execute(
            update(USER_TABLE)
            .where(USER_TABLE.c.user_id == item["user_id"])
            .values(**item["after"])
        )


def write_audit(args: argparse.Namespace, plan: dict[str, Any], team_json: Path) -> None:
    log_root = resolve_log_root(args)
    log_root.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "environment": args.environment,
        "teamJson": str(team_json),
        "inserted": plan["inserts"],
        "updated": plan["updates"],
        "extraDatabaseUsers": plan["extras"],
        "user": getpass.getuser(),
        "machine": socket.gethostname(),
    }
    with (log_root / "team_user_sync_audit.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, default=str, sort_keys=True) + "\n")


def execute(args: argparse.Namespace) -> None:
    database_path = resolve_database_path(args)
    team_json = Path(args.team_json)
    team_users = load_team_users(team_json)
    engine = connect(database_path)

    with engine.begin() as connection:
        db_users = fetch_db_users(connection)
        plan = build_plan(team_users, db_users)
        print_plan(plan, args.apply)
        if not args.apply:
            return
        if not has_changes(plan):
            print("No changes to apply.")
            return
        run_backup(args)
        apply_plan(connection, plan)
        write_audit(args, plan, team_json)
        print("Team user sync applied.")


def main() -> int:
    args = parse_args()
    try:
        execute(args)
        return 0
    except (ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
