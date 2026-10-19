"""Draft workflow for loader editorial work."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from flask import current_app
from sqlalchemy import String, cast, or_, select
from werkzeug.datastructures import FileStorage, MultiDict
from werkzeug.utils import secure_filename

from backend.extensions import db
from backend.services.content_blocks import build_production_asset_url
from backend.repositories import generate_path, select_image_by_block, select_text_by_block, select_video_by_block
from backend.models import Block, Draft, DraftMedia, Project, Task
from backend.services.rag.refresh_markers import mark_rag_refresh_needed
from backend.services.thumbnails import prepare_thumbnail

DRAFT_STATUS_ACTIVE = "active"
DRAFT_STATUS_PUBLISHED = "published"
DRAFT_STATUS_DISCARDED = "discarded"
DRAFT_INTENT_CREATE_TASK = "create_task"
DRAFT_INTENT_EDIT_TASK = "edit_task"

VALID_DRAFT_STATUSES = {
    DRAFT_STATUS_ACTIVE,
    DRAFT_STATUS_PUBLISHED,
    DRAFT_STATUS_DISCARDED,
}
VALID_DRAFT_INTENTS = {DRAFT_INTENT_CREATE_TASK, DRAFT_INTENT_EDIT_TASK}


class DraftValidationError(Exception):
    """Structured validation error for Draft workflow requests."""

    def __init__(self, fields: dict[str, str], message: str = "Draft validation failed.") -> None:
        super().__init__(message)
        self.fields = fields
        self.message = message


class DraftNotFoundError(Exception):
    """Raised when a Draft does not exist."""


class SourceTaskNotFoundError(Exception):
    """Raised when the Production Task selected for editing does not exist."""


class TaskDeleteConfirmationError(Exception):
    """Raised when a soft-delete confirmation does not match the Production Task."""


class TaskAlreadyDeletedError(Exception):
    """Raised when a Production Task has already been soft-deleted."""


class DraftMediaNotFoundError(Exception):
    """Raised when Draft Media does not exist."""


def list_editable_tasks(query: str = "") -> list[Task]:
    """Return Production Tasks available for edit-Draft creation."""

    stmt = (
        select(Task)
        .join(Task.project)
        .where(Task.deleted_at.is_(None))
        .order_by(Task.project_id.asc(), Task.task_no.asc())
    )
    cleaned_query = query.strip()
    if cleaned_query:
        pattern = f"%{cleaned_query}%"
        stmt = stmt.where(
            or_(
                Task.project_id.ilike(pattern),
                Task.name.ilike(pattern),
                cast(Task.task_year, String).ilike(pattern),
                cast(Project.year, String).ilike(pattern),
                Project.name.ilike(pattern),
            )
        )

    return db.session.scalars(stmt).all()


def open_edit_draft(project_id: str, task_no: int) -> tuple[Draft, bool]:
    """Create or return the single Active edit-Draft for a Production Task."""

    task = db.session.get(Task, (project_id, task_no))
    if task is None or task.deleted_at is not None:
        raise SourceTaskNotFoundError()

    existing = db.session.scalars(
        select(Draft)
        .where(
            Draft.status == DRAFT_STATUS_ACTIVE,
            Draft.intent == DRAFT_INTENT_EDIT_TASK,
            Draft.source_project_id == project_id,
            Draft.source_task_no == task_no,
        )
        .order_by(Draft.updated_at.desc(), Draft.draft_id.desc())
    ).first()
    if existing is not None:
        return existing, False

    now = datetime.now(timezone.utc)
    draft = Draft(
        status=DRAFT_STATUS_ACTIVE,
        intent=DRAFT_INTENT_EDIT_TASK,
        source_project_id=project_id,
        source_task_no=task_no,
        title=f"Edit {task.name}",
        payload_json=_task_to_edit_payload(task),
        created_at=now,
        updated_at=now,
    )
    db.session.add(draft)
    db.session.commit()
    return draft, True


def serialize_editable_task(task: Task) -> dict[str, Any]:
    """Return one Production Task option for the loader edit picker."""

    return {
        "projectId": task.project_id,
        "projectName": task.project.name if task.project else None,
        "taskNo": task.task_no,
        "taskName": task.name,
        "taskYear": task.task_year,
        "thumbnailUrl": build_production_asset_url(task, "thumbnail.png" if (generate_path(task) / "thumbnail.gif").exists() else "thumbnail.webp"),
    }

def soft_delete_task(project_id: str, task_no: int, confirmation_name: str, *, deleted_by: str = "loader") -> Task:
    """Soft-delete a Production Task after exact-name confirmation."""

    task = db.session.get(Task, (project_id, task_no))
    if task is None:
        raise SourceTaskNotFoundError()
    if task.deleted_at is not None:
        raise TaskAlreadyDeletedError()
    if confirmation_name != task.name:
        raise TaskDeleteConfirmationError()

    now = datetime.now(timezone.utc)
    task.deleted_at = now
    task.deleted_by = deleted_by

    active_edit_drafts = db.session.scalars(
        select(Draft).where(
            Draft.status == DRAFT_STATUS_ACTIVE,
            Draft.intent == DRAFT_INTENT_EDIT_TASK,
            Draft.source_project_id == project_id,
            Draft.source_task_no == task_no,
        )
    ).all()
    for draft in active_edit_drafts:
        draft.status = DRAFT_STATUS_DISCARDED
        draft.updated_at = now

    mark_rag_refresh_needed(project_id, task_no)
    db.session.commit()
    return task


def create_draft(data: dict[str, Any], files: MultiDict[str, FileStorage] | None = None) -> Draft:
    """Create an Active Draft from a saved loader form snapshot."""

    intent = str(data.get("intent", "")).strip()
    title = str(data.get("title", "")).strip()
    payload = _coerce_payload(data.get("payload"))
    fields: dict[str, str] = {}

    if intent not in VALID_DRAFT_INTENTS:
        fields["intent"] = "Unsupported draft intent."
    if payload is None:
        fields["payload"] = "Must be an object."

    if fields:
        raise DraftValidationError(fields)

    now = datetime.now(timezone.utc)
    draft = Draft(
        status=DRAFT_STATUS_ACTIVE,
        intent=intent,
        title=title or "Untitled draft",
        payload_json=deepcopy(payload),
        created_at=now,
        updated_at=now,
    )
    db.session.add(draft)
    db.session.flush()
    draft.payload_json = _stage_payload_media(draft, draft.payload_json, files or MultiDict())
    db.session.commit()
    return draft


def update_draft(draft_id: int, data: dict[str, Any], files: MultiDict[str, FileStorage] | None = None) -> Draft:
    """Update an existing Active Draft from a saved loader form snapshot."""

    draft = get_draft(draft_id)
    _ensure_active_draft(draft, "updated")

    intent = str(data.get("intent", draft.intent)).strip()
    title = str(data.get("title", draft.title)).strip()
    payload = _coerce_payload(data.get("payload"))
    fields: dict[str, str] = {}

    if intent not in VALID_DRAFT_INTENTS:
        fields["intent"] = "Unsupported draft intent."
    if payload is None:
        fields["payload"] = "Must be an object."

    if fields:
        raise DraftValidationError(fields)

    draft.intent = intent
    draft.title = title or "Untitled draft"
    draft.payload_json = _stage_payload_media(draft, deepcopy(payload), files or MultiDict())
    draft.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    return draft


def discard_draft(draft_id: int) -> Draft:
    """Mark an Active Draft as discarded."""

    draft = get_draft(draft_id)
    _ensure_active_draft(draft, "discarded")

    draft.status = DRAFT_STATUS_DISCARDED
    draft.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    return draft


def get_draft(draft_id: int) -> Draft:
    """Return one Draft by id."""

    draft = db.session.get(Draft, draft_id)
    if draft is None:
        raise DraftNotFoundError()
    return draft


def get_draft_media(draft_media_id: int) -> tuple[DraftMedia, Path]:
    """Return one staged Draft Media record and its file path."""

    media = db.session.get(DraftMedia, draft_media_id)
    if media is None:
        raise DraftMediaNotFoundError()

    path = _draft_media_path(media)
    if not path.exists():
        raise DraftMediaNotFoundError()
    return media, path


def list_active_drafts() -> list[Draft]:
    """Return all Active Drafts in most-recently-updated order."""

    return db.session.scalars(
        select(Draft)
        .where(Draft.status == DRAFT_STATUS_ACTIVE)
        .order_by(Draft.updated_at.desc(), Draft.draft_id.desc())
    ).all()


def serialize_draft(draft: Draft) -> dict[str, Any]:
    """Return the browser-facing Draft representation."""

    return {
        "draftId": draft.draft_id,
        "status": draft.status,
        "intent": draft.intent,
        "sourceProjectId": draft.source_project_id,
        "sourceTaskNo": draft.source_task_no,
        "title": draft.title,
        "payload": draft.payload_json,
        "createdAt": _isoformat(draft.created_at),
        "updatedAt": _isoformat(draft.updated_at),
        "publishedProjectId": draft.published_project_id,
        "publishedTaskNo": draft.published_task_no,
    }


def serialize_draft_media(media: DraftMedia) -> dict[str, Any]:
    """Return a browser-facing Draft Media reference."""

    return {
        "draftMediaId": media.draft_media_id,
        "filename": media.filename,
        "originalFilename": media.original_filename,
        "contentType": media.content_type,
        "byteSize": media.byte_size,
        "url": f"/api/loader/draft-media/{media.draft_media_id}",
        "posterUrl": f"/api/loader/draft-media/{media.draft_media_id}?poster=1"
        if media.filename.startswith("thumbnail-") and media.content_type in ("video/mp4", "image/gif") else None,
    }



def _task_to_edit_payload(task: Task) -> dict[str, Any]:
    project = task.project
    blocks = db.session.scalars(
        select(Block)
        .where(Block.project_id == task.project_id, Block.task_no == task.task_no)
        .order_by(Block.block_no.asc())
    ).all()

    return {
        "projectMode": "existing",
        "projectSelect": task.project_id,
        "projectContext": {
            "projectId": project.project_id,
            "name": project.name,
            "year": project.year,
            "client": project.client,
            "collaborators": project.collaborators,
            "confidential": project.confidential,
        },
        "taskName": task.name,
        "taskYear": str(task.task_year),
        "visibilityId": str(task.visibility_id),
        "categoryId": str(task.category_id),
        "selectedPeople": [user_task.user_id for user_task in task.user_tasks],
        "thumbnail": _task_thumbnail_to_edit_payload(task),
        "contentType": "link_page" if task.link else "upload_new",
        "externalLink": task.link or "",
        "enableRag": task.enable_rag,
        "blocks": [_block_to_edit_payload(block) for block in blocks],
    }


def _task_thumbnail_to_edit_payload(task: Task) -> dict[str, Any] | None:
    if (generate_path(task) / "thumbnail.gif").exists():
        reference = _production_media_ref(task, "thumbnail.gif")
        reference["posterUrl"] = build_production_asset_url(task, "thumbnail.png")
        return {"productionMedia": reference}
    thumbnail_path = generate_path(task) / "thumbnail.webp"
    if not thumbnail_path.exists():
        return None

    filename = "thumbnail.mp4" if (thumbnail_path.parent / "thumbnail.mp4").exists() else "thumbnail.webp"
    reference = _production_media_ref(task, filename)
    reference["posterUrl"] = build_production_asset_url(task, "thumbnail.webp")
    return {"productionMedia": reference}


def _production_media_ref(task: Task, filename: str) -> dict[str, str]:
    return {
        "filename": filename,
        "url": build_production_asset_url(task, filename),
    }


def _block_to_edit_payload(block: Block) -> dict[str, Any]:
    return {
        "id": f"source-block-{block.block_no}",
        "type": block.block_type,
        "texts": [text.content for text in select_text_by_block(block)],
        "images": [
            {
                "id": f"source-image-{block.block_no}-{image.image_no}",
                "caption": image.caption,
                "productionMedia": _production_media_ref(block.task, image.filename),
            }
            for image in select_image_by_block(block)
        ],
        "videos": [
            {
                "id": f"source-video-{block.block_no}-{video.video_no}",
                "caption": video.caption,
                "productionMedia": _production_media_ref(block.task, video.filename),
            }
            for video in select_video_by_block(block)
        ],
    }


def _ensure_active_draft(draft: Draft, action: str) -> None:
    if draft.status != DRAFT_STATUS_ACTIVE:
        raise DraftValidationError({"draft": f"Only active drafts can be {action}."})


def _coerce_payload(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def _stage_payload_media(
    draft: Draft,
    value: Any,
    files: MultiDict[str, FileStorage],
    *, thumbnail: bool = False,
) -> Any:
    if isinstance(value, list):
        return [_stage_payload_media(draft, item, files) for item in value]

    if not isinstance(value, dict):
        return value

    next_value = {key: _stage_payload_media(draft, item, files, thumbnail=key == "thumbnail") for key, item in value.items()}
    field_name = next_value.pop("draftMediaField", None)
    if isinstance(field_name, str):
        storage = files.get(field_name)
        if storage is not None and storage.filename:
            next_value["draftMedia"] = serialize_draft_media(_stage_file(draft, storage, thumbnail=thumbnail))
    return next_value


def _stage_file(draft: Draft, storage: FileStorage, *, thumbnail: bool = False) -> DraftMedia:
    original_filename = secure_filename(storage.filename or "upload") or "upload"
    suffix = Path(original_filename).suffix
    staged_filename = f"{uuid4().hex}{suffix}"
    folder = _draft_folder(draft)
    folder.mkdir(parents=True, exist_ok=True)
    if thumbnail:
        try:
            path = prepare_thumbnail(storage, folder, f"thumbnail-{uuid4().hex}")
        except ValueError as exc:
            db.session.rollback()
            raise DraftValidationError({"thumbnail": str(exc)}, str(exc)) from exc
        staged_filename = path.name
        byte_size = path.stat().st_size
        content_type = {".mp4": "video/mp4", ".gif": "image/gif", ".webp": "image/webp"}[path.suffix]
    else:
        content = storage.read()
        (folder / staged_filename).write_bytes(content)
        byte_size = len(content)
        content_type = storage.mimetype or "application/octet-stream"
    media = DraftMedia(
        draft=draft,
        filename=staged_filename,
        original_filename=original_filename,
        content_type=content_type,
        byte_size=byte_size,
        created_at=datetime.now(timezone.utc),
    )
    db.session.add(media)
    db.session.flush()
    return media


def _draft_folder(draft: Draft) -> Path:
    return Path(current_app.config["DRAFT_ASSETS_ROOT"]) / str(draft.draft_id)


def _draft_media_path(media: DraftMedia) -> Path:
    return Path(current_app.config["DRAFT_ASSETS_ROOT"]) / str(media.draft_id) / media.filename


def _isoformat(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()
