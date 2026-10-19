"""Copy one production RAG task without loading Flask or contacting Azure.

Transport is a JSON/ZIP bundle. The PowerShell wrapper supplies explicit database,
asset and state paths. Production is export-only; imports own a dedicated project.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import tempfile
import zipfile

TABLES = ("project", "category", "visibility", "user", "task", "user_task", "block", "text", "image", "video")
CHILDREN = ("text", "image", "video", "block", "user_task", "rag_refresh_marker")


class RecoveryRequired(RuntimeError):
    """An interrupted rollback needs operator recovery before another import."""


def connect(database: Path, *, readonly=False):
    if not database.is_file():
        raise ValueError(f"Database does not exist: {database}")
    connection = sqlite3.connect(database.resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rw"), uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def rows(connection, table, where="", parameters=()):
    return [dict(row) for row in connection.execute(f'SELECT * FROM "{table}" ' + where, parameters)]


def safe_relative(value: str) -> Path:
    path = PurePosixPath(value)
    if not value or path.is_absolute() or any(p in {"..", "."} or ":" in p or "\\" in p for p in path.parts):
        raise ValueError("Unsafe media path")
    return Path(*path.parts)


def asset_directory(project, task):
    return safe_relative(f"{project['project_id']}_{project['name'].replace(' ', '_')}/{task['task_no']:03d}_{task['name'].replace(' ', '_')}")


def contained(root, relative):
    root = root.resolve()
    result = (root / relative).resolve()
    if result == root or not result.is_relative_to(root):
        raise ValueError("Path escapes the selected asset root")
    return result


def export_task(database: Path, assets: Path, project_id: str, task_no: int, bundle: Path):
    with closing(connect(database, readonly=True)) as source:
        source.execute("BEGIN")
        selected = rows(source, "task", "WHERE project_id=? AND task_no=?", (project_id, task_no))
        if not selected or selected[0]["deleted_at"] or not selected[0]["enable_rag"]:
            raise ValueError("Production RAG Tester is missing, deleted, or RAG-disabled; destination unchanged.")
        task = selected[0]
        content = {"task": selected}
        for table in ("project", "category", "visibility"):
            key = table + "_id"
            content[table] = rows(source, table, f'WHERE {key}=?', (task[key],))
        if any(len(content[table]) != 1 for table in ("project", "category", "visibility")):
            raise ValueError("Source task dependencies are incomplete")
        for table in ("user_task", "block", "text", "image", "video"):
            content[table] = rows(source, table, "WHERE project_id=? AND task_no=?", (project_id, task_no))
        content["user"] = rows(source, "user", "WHERE user_id IN (SELECT user_id FROM user_task WHERE project_id=? AND task_no=?)", (project_id, task_no))
        relative = asset_directory(content["project"][0], task)
        task_assets = contained(assets, relative)
        if not (task_assets / "thumbnail.webp").is_file():
            raise ValueError("Production task thumbnail is missing")
        for table in ("image", "video"):
            for row in content[table]:
                if not contained(task_assets, safe_relative(row["filename"])).is_file():
                    raise ValueError(f"Production {table} media is missing")
        manifest = {"version": 1, "project_id": project_id, "task_no": task_no,
                    "source_database": str(database.resolve()), "tables": content,
                    "schema": rows(source, "alembic_version")}
        # Write beside the requested bundle and publish only a complete archive.
        bundle.parent.mkdir(parents=True, exist_ok=True)
        temporary = bundle.with_suffix(".partial")
        try:
            with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("manifest.json", json.dumps(manifest))
                for file in task_assets.rglob("*"):
                    if file.is_symlink() or not file.resolve().is_relative_to(task_assets.resolve()):
                        raise ValueError("Task media must not contain links outside the task")
                    if file.is_file():
                        archive.write(file, "assets/" + file.relative_to(task_assets).as_posix())
            temporary.replace(bundle)
        finally:
            temporary.unlink(missing_ok=True)


def _insert(connection, table, row):
    columns = list(row)
    expected = {item[1] for item in connection.execute(f'PRAGMA table_info("{table}")')}
    if set(columns) != expected:
        raise ValueError(f"Schema mismatch for {table}; deploy/migrate both environments first")
    quoted = ",".join('"' + column + '"' for column in columns)
    connection.execute(f'INSERT INTO "{table}" ({quoted}) VALUES ({",".join("?" for _ in columns)})', tuple(row.values()))


def import_task(database: Path, assets: Path, state_path: Path, bundle: Path, *, environment: str):
    if environment not in {"local", "development"}:
        raise ValueError("Production is export-only")
    state_path.parent.mkdir(parents=True, exist_ok=True)
    # A leftover lock indicates interrupted work. Recover from the backup before retrying.
    lock_path = state_path.with_suffix(".lock")
    lock = lock_path.open("x")
    recovered = True
    try:
        return _import_task(database, assets, state_path, bundle)
    except RecoveryRequired:
        recovered = False
        raise
    finally:
        lock.close()
        if recovered:
            lock_path.unlink(missing_ok=True)


def _import_task(database, assets, state_path, bundle):
    with zipfile.ZipFile(bundle) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        if manifest.get("version") != 1 or set(manifest["tables"]) != set(TABLES):
            raise ValueError("Unsupported task bundle")
        project_id, task_no = manifest["project_id"], manifest["task_no"]
        if not isinstance(project_id, str) or not project_id or type(task_no) is not int or task_no < 0:
            raise ValueError("Invalid task identity")
        if Path(manifest["source_database"]).resolve() == database.resolve():
            raise ValueError("Refusing to import into the production source database")
        content = manifest["tables"]
        if any(len(content[table]) != 1 for table in ("task", "project", "category", "visibility")):
            raise ValueError("Bundle must contain exactly one task and its parent dependencies")
        task, project = content["task"][0], content["project"][0]
        if task["deleted_at"] or not task["enable_rag"] or project["project_id"] != project_id:
            raise ValueError("Bundle task is ineligible")
        for table in ("task", "user_task", "block", "text", "image", "video"):
            if any((row["project_id"], row["task_no"]) != (project_id, task_no) for row in content[table]):
                raise ValueError("Bundle contains unrelated task records")
        relative = asset_directory(project, task)
        destination = contained(assets, relative)
        previous = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else None
        if previous and (previous.get("project_id"), previous.get("task_no"), previous.get("database")) != (project_id, task_no, str(database.resolve())):
            raise ValueError("Destination already owns a different tester; resolve it explicitly")
        old_assets = contained(assets, safe_relative(previous["asset_directory"])) if previous else None
        if destination.exists() and destination != old_assets:
            raise ValueError("Destination media path collides with unrelated content")
        with tempfile.TemporaryDirectory(prefix="rag-tester-", dir=state_path.parent) as staging:
            staged = Path(staging) / "assets"
            staged.mkdir()
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise ValueError("Duplicate archive entries")
            for name in names:
                if name == "manifest.json":
                    continue
                if not name.startswith("assets/"):
                    raise ValueError("Unexpected archive entry")
                target = contained(staged, safe_relative(name[len("assets/"):]))
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(name))
            if not (staged / "thumbnail.webp").is_file():
                raise ValueError("Bundle thumbnail is missing")
            for table in ("image", "video"):
                for row in content[table]:
                    if not contained(staged, safe_relative(row["filename"])).is_file():
                        raise ValueError("Bundle media is missing")
            with closing(connect(database)) as target:
                if rows(target, "alembic_version") != manifest["schema"]:
                    raise ValueError("Migration revisions differ; migrate destination before copying")
                # Keep a recoverable DB snapshot before touching destination data/media.
                backup = state_path.parent / "rag-tester-backups" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
                backup.mkdir(parents=True)
                with closing(sqlite3.connect(backup / "database.sqlite3")) as snapshot:
                    target.backup(snapshot)
                if previous:
                    shutil.copy2(state_path, backup / "state.json")
                moved_old = installed = False
                try:
                    target.execute("BEGIN IMMEDIATE")
                    existing = rows(target, "project", "WHERE project_id=?", (project_id,))
                    if existing and not previous:
                        raise ValueError("Project identity collides with existing destination content")
                    if rows(target, "task", "WHERE project_id=? AND task_no<>?", (project_id, task_no)):
                        raise ValueError("Tester project contains unrelated tasks; refusing to replace it")
                    if rows(target, "draft", "WHERE source_project_id=? AND source_task_no=? AND status='active'", (project_id, task_no)):
                        raise ValueError("Discard or publish the active destination draft before refreshing")
                    for table in ("category", "visibility", "user"):
                        key = table + "_id"
                        for row in content[table]:
                            found = rows(target, table, f"WHERE {key}=?", (row[key],))
                            if found and found[0] != row:
                                raise ValueError(f"Conflicting {table} identity; unrelated records left untouched")
                            if not found:
                                _insert(target, table, row)
                    for table in CHILDREN:
                        target.execute(f'DELETE FROM "{table}" WHERE project_id=? AND task_no=?', (project_id, task_no))
                    target.execute("DELETE FROM task WHERE project_id=? AND task_no=?", (project_id, task_no))
                    target.execute("DELETE FROM project WHERE project_id=?", (project_id,))
                    for table in ("project", "task", "user_task", "block", "text", "image", "video"):
                        for row in content[table]:
                            _insert(target, table, row)
                    if target.execute("PRAGMA foreign_key_check").fetchone():
                        raise ValueError("Destination has invalid foreign keys")
                    if old_assets and old_assets.exists():
                        old_assets.rename(backup / "assets")
                        moved_old = True
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    installed = True  # A copy can fail after creating some files.
                    # Create under the destination so IIS permissions are inherited.
                    # Moving from TemporaryDirectory preserves its restricted Windows ACL.
                    shutil.copytree(staged, destination)
                    state = {"version": 1, "project_id": project_id, "task_no": task_no,
                             "database": str(database.resolve()), "asset_directory": relative.as_posix()}
                    pending = state_path.with_suffix(".pending")
                    pending.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
                    pending.replace(state_path)
                    target.commit()
                except BaseException:
                    try:
                        target.rollback()
                        if installed and destination.exists():
                            # destination was resolved beneath the explicit asset root above.
                            shutil.rmtree(destination)
                        if moved_old:
                            old_assets.parent.mkdir(parents=True, exist_ok=True)
                            shutil.move(str(backup / "assets"), str(old_assets))
                        if previous:
                            state_path.write_text(json.dumps(previous, indent=2) + "\n", encoding="utf-8")
                        else:
                            state_path.unlink(missing_ok=True)
                    except BaseException as recovery_error:
                        raise RecoveryRequired(f"Restore from {backup} before removing the import lock.") from recovery_error
                    raise
                return backup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("export", "import"))
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--project-id")
    parser.add_argument("--task-no", type=int)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--environment", choices=("local", "development"))
    args = parser.parse_args()
    if args.operation == "export":
        if not args.project_id or args.task_no is None:
            parser.error("export requires --project-id and --task-no")
        export_task(args.database, args.assets, args.project_id, args.task_no, args.bundle)
        print("Production task exported; source database unchanged.")
    else:
        if not args.state or not args.environment:
            parser.error("import requires --state and --environment")
        backup = import_task(args.database, args.assets, args.state, args.bundle, environment=args.environment)
        print(f"RAG Tester refreshed. Recovery snapshot: {backup}")


if __name__ == "__main__":
    main()
