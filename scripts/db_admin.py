from __future__ import annotations

import argparse
import getpass
import json
import os
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import String, Table, and_, create_engine, delete, or_, select, update
from sqlalchemy.sql.sqltypes import Boolean, Integer

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.models import Block, Category, Image, Project, Task, Text, User, UserTask, Video, Visibility  # noqa: E402

MODEL_TABLES = [
    Category.__table__,
    Visibility.__table__,
    Project.__table__,
    Task.__table__,
    User.__table__,
    UserTask.__table__,
    Block.__table__,
    Text.__table__,
    Image.__table__,
    Video.__table__,
]
TABLES: dict[str, Table] = {table.name: table for table in MODEL_TABLES}
CREATE_MESSAGE = "Create is not available in this CLI; new records should be added through application code."
NULL_SENTINEL = "<NULL>"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="DesignAtlas database admin CLI.")
    parser.add_argument("--environment", choices=("development", "production"), default=os.environ.get("APP_ENV", "development"))
    parser.add_argument("--database-path", default=os.environ.get("DATABASE_PATH"))
    parser.add_argument("--log-root", default=os.environ.get("LOG_ROOT"))
    parser.add_argument("--backup-script")
    parser.add_argument("--target-folder")
    parser.add_argument("--sites-root", default=r"C:\inetpub\sites")
    parser.add_argument("--yes", action="store_true", help="Skip confirmations for non-production commands.")
    parser.add_argument("action", nargs="?", choices=("interactive", "list", "search", "show", "update", "delete", "create"), default="interactive")
    parser.add_argument("--table", choices=sorted(TABLES))
    parser.add_argument("--pk", action="append", default=[], help="Primary key value as column=value. Repeat for composite keys.")
    parser.add_argument("--set", dest="sets", action="append", default=[], help="Update value as column=value. Repeat for multiple fields.")
    parser.add_argument("--query", default="_")
    parser.add_argument("--limit", type=int, default=25)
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


def table_columns(table: Table):
    return list(table.columns)


def primary_key_columns(table: Table):
    return list(table.primary_key.columns)


def row_to_dict(row: Any) -> dict[str, Any]:
    return dict(row._mapping)


def format_value(value: Any) -> str:
    if value is None:
        return "NULL"
    return str(value)


def format_row(row: dict[str, Any]) -> str:
    return " | ".join(f"{key}={format_value(value)}" for key, value in row.items())


def print_rows(rows: list[dict[str, Any]]) -> None:
    if not rows:
        print("No rows found.")
        return
    for row in rows:
        print(format_row(row))


def coerce_value(column, value: str) -> Any:
    if value == NULL_SENTINEL:
        if not column.nullable and not column.primary_key:
            raise ValueError(f"{column.name} is not nullable.")
        return None
    if isinstance(column.type, Integer):
        return int(value)
    if isinstance(column.type, Boolean):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "yes", "y"}:
            return True
        if lowered in {"0", "false", "no", "n"}:
            return False
        raise ValueError(f"{column.name} expects a boolean value.")
    return value


def parse_pairs(values: list[str], valid_columns: dict[str, Any]) -> dict[str, Any]:
    parsed: dict[str, Any] = {}
    for item in values:
        if "=" not in item:
            raise ValueError(f"Expected column=value, got: {item}")
        name, raw_value = item.split("=", 1)
        name = name.strip()
        if name not in valid_columns:
            raise ValueError(f"Unknown column: {name}")
        parsed[name] = coerce_value(valid_columns[name], raw_value)
    return parsed


def pk_filter(table: Table, pk_values: dict[str, Any]):
    pk_names = [column.name for column in primary_key_columns(table)]
    missing = [name for name in pk_names if name not in pk_values]
    extra = [name for name in pk_values if name not in pk_names]
    if missing:
        raise ValueError("Missing primary key field(s): " + ", ".join(missing))
    if extra:
        raise ValueError("Not primary key field(s): " + ", ".join(extra))
    return and_(*(table.c[name] == pk_values[name] for name in pk_names))


def fetch_one(connection, table: Table, pk_values: dict[str, Any]) -> dict[str, Any] | None:
    row = connection.execute(select(table).where(pk_filter(table, pk_values))).first()
    return row_to_dict(row) if row else None


def run_backup(args: argparse.Namespace) -> None:
    if args.environment != "production":
        return
    if not args.backup_script:
        raise RuntimeError("Production mutations require --backup-script.")
    script_path = Path(args.backup_script)
    if not script_path.exists():
        raise RuntimeError(f"Backup script was not found: {script_path}")
    if not args.target_folder:
        raise RuntimeError("Production mutations require --target-folder for backup.")
    command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script_path), "-Environment", args.environment, "-TargetFolder", args.target_folder, "-SitesRoot", args.sites_root]
    print("Creating production backup before mutation...")
    subprocess.run(command, check=True)


def write_audit(args: argparse.Namespace, table_name: str, action_name: str, pk_values: dict[str, Any], before: dict[str, Any] | None, after: dict[str, Any] | None) -> None:
    log_root = resolve_log_root(args)
    log_root.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "environment": args.environment,
        "table": table_name,
        "action": action_name,
        "primaryKey": pk_values,
        "before": before,
        "after": after,
        "user": getpass.getuser(),
        "machine": socket.gethostname(),
    }
    with (log_root / "db_admin_audit.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, default=str, sort_keys=True) + "\n")


def confirm(prompt: str, required_text: str | None, args: argparse.Namespace) -> bool:
    if args.yes and args.environment != "production":
        return True
    print(prompt)
    if required_text:
        answer = input(f"Type {required_text!r} to continue: ")
        return answer == required_text
    return input("Continue? [y/N]: ").strip().lower() == "y"


def list_rows(connection, table: Table, limit: int) -> list[dict[str, Any]]:
    rows = connection.execute(select(table).limit(limit)).all()
    return [row_to_dict(row) for row in rows]


def search_rows(connection, table: Table, query: str, limit: int) -> list[dict[str, Any]]:
    if not query:
        return list_rows(connection, table, limit)
    conditions = [table.c[column.name].cast(String).like(f"%{query}%") for column in table_columns(table)]
    rows = connection.execute(select(table).where(or_(*conditions)).limit(limit)).all()
    return [row_to_dict(row) for row in rows]


def choose(options: list[str], label: str) -> str:
    for index, option in enumerate(options, start=1):
        print(f"{index}. {option}")
    while True:
        answer = input(label + ": ").strip()
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]
        if answer in options:
            return answer
        print("Choose a listed option.")


def prompt_pk(table: Table) -> dict[str, Any]:
    values: dict[str, Any] = {}
    columns = {column.name: column for column in table_columns(table)}
    for column in primary_key_columns(table):
        raw_value = input(f"{column.name}: ")
        values[column.name] = coerce_value(columns[column.name], raw_value)
    return values


def prompt_updates(table: Table) -> dict[str, Any]:
    editable = [column.name for column in table_columns(table) if not column.primary_key]
    columns = {column.name: column for column in table_columns(table)}
    updates: dict[str, Any] = {}
    while True:
        column_name = choose(editable + ["done"], "Field to update")
        if column_name == "done":
            break
        raw_value = input(f"New value for {column_name} (use <NULL> for null): ")
        updates[column_name] = coerce_value(columns[column_name], raw_value)
    return updates


def interactive(args: argparse.Namespace) -> None:
    print(CREATE_MESSAGE)
    args.table = choose(sorted(TABLES), "Table")
    args.action = choose(["list", "search", "show", "update", "delete"], "Action")
    if args.action == "search":
        args.query = input("Search text: ")
    if args.action in {"show", "update", "delete"}:
        print("Primary key:")
        table = TABLES[args.table]
        pk_values = prompt_pk(table)
        args.pk = [f"{name}={value}" for name, value in pk_values.items()]
    if args.action == "update":
        table = TABLES[args.table]
        updates = prompt_updates(table)
        args.sets = [f"{name}={value if value is not None else NULL_SENTINEL}" for name, value in updates.items()]


def execute(args: argparse.Namespace) -> None:
    if args.action == "interactive":
        interactive(args)
    if args.action == "create":
        print(CREATE_MESSAGE)
        return
    if not args.table:
        raise SystemExit("--table is required outside interactive mode.")
    table = TABLES[args.table]
    columns = {column.name: column for column in table_columns(table)}
    database_path = resolve_database_path(args)
    engine = connect(database_path)
    with engine.begin() as connection:
        if args.action == "list":
            print_rows(list_rows(connection, table, args.limit))
            return
        if args.action == "search":
            print_rows(search_rows(connection, table, args.query, args.limit))
            return
        pk_values = parse_pairs(args.pk, columns)
        before = fetch_one(connection, table, pk_values)
        if before is None:
            raise SystemExit("No row matched the supplied primary key.")
        if args.action == "show":
            print(format_row(before))
            return
        if args.action == "update":
            updates = parse_pairs(args.sets, columns)
            pk_names = {column.name for column in primary_key_columns(table)}
            updates = {name: value for name, value in updates.items() if name not in pk_names}
            if not updates:
                raise SystemExit("No non-primary-key fields were supplied for update.")
            after_preview = {**before, **updates}
            print("Before:")
            print(format_row(before))
            print("After:")
            print(format_row(after_preview))
            required = args.table + " " + ",".join(str(pk_values[column.name]) for column in primary_key_columns(table))
            if not confirm("Update one row?", required if args.environment == "production" else None, args):
                print("Cancelled.")
                return
            run_backup(args)
            connection.execute(update(table).where(pk_filter(table, pk_values)).values(**updates))
            write_audit(args, args.table, "update", pk_values, before, after_preview)
            print("Updated one row.")
            return
        if args.action == "delete":
            print("Delete preview:")
            print(format_row(before))
            print("No bulk delete is available. Foreign-key constraints and cascades are controlled by the database schema.")
            required = args.table + " " + ",".join(str(pk_values[column.name]) for column in primary_key_columns(table))
            if not confirm("Delete one row?", required if args.environment == "production" else None, args):
                print("Cancelled.")
                return
            run_backup(args)
            connection.execute(delete(table).where(pk_filter(table, pk_values)))
            write_audit(args, args.table, "delete", pk_values, before, None)
            print("Deleted one row.")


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