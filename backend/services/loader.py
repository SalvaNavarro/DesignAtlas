"""
Loader ingestion and preview orchestration.
"""

from __future__ import annotations

import shutil
import re
from datetime import datetime, timezone
from contextlib import ExitStack
from typing import Any
from uuid import uuid4

from werkzeug.datastructures import FileStorage

from flask import Request

from backend.extensions import db
from backend.models import Block, Category, Draft, Project, Task, User, Visibility
from backend.repositories import (
    create_block,
    create_image,
    create_project,
    create_task,
    create_text,
    create_thumbnail,
    create_user_task,
    create_video,
    generate_path,
    save_video_file,
)
from backend.services.content_blocks import serialize_task_content
from backend.services.media import ImageConverter, image_upload_extension
from backend.services.thumbnails import THUMBNAIL_FILES, install_thumbnail
from backend.services.drafts import (
    DRAFT_INTENT_CREATE_TASK,
    DRAFT_INTENT_EDIT_TASK,
    DRAFT_STATUS_ACTIVE,
    DRAFT_STATUS_PUBLISHED,
    DraftNotFoundError,
    get_draft,
    get_draft_media,
)
from backend.services.previews import (
    build_preview_asset_url,
    create_preview_id,
    get_preview_folder,
    save_preview_image,
    save_preview_video,
)
from backend.services.rag.refresh_markers import mark_rag_refresh_needed

IMAGE_CONVERTER = ImageConverter()


BLOCK_ID_RE = re.compile(r"^blocks\[(\d+)\]\[blockID\]$")
BLOCK_TYPE_RE = re.compile(r"^blocks\[(\d+)\]\[blockType\]$")
TEXT_RE = re.compile(r"^blocks\[(\d+)\]\[texts\]\[(\d+)\]\[content\]$")
IMG_CAP_RE = re.compile(r"^blocks\[(\d+)\]\[images\]\[(\d+)\]\[caption\]$")
IMG_FILE_RE = re.compile(r"^blocks\[(\d+)\]\[images\]\[(\d+)\]\[file\]$")
VIDEO_CAP_RE = re.compile(r"^blocks\[(\d+)\]\[videos\]\[(\d+)\]\[caption\]$")
VIDEO_FILE_RE = re.compile(r"^blocks\[(\d+)\]\[videos\]\[(\d+)\]\[file\]$")

ALLOWED_BLOCK_TYPES = {
    "single-text",
    "single-image",
    "two-images",
    "three-images",
    "four-images",
    "one-image-one-text-right",
    "one-image-one-text-left",
    "one-image-one-text-portrait-right",
    "one-image-one-text-portrait-left",
    "single-video",
}


class LoaderValidationError(Exception):
    """Structured validation error for loader requests."""

    def __init__(self, fields: dict[str, str], message: str = "Loader request validation failed.") -> None:
        super().__init__(message)
        self.fields = fields
        self.message = message


def parse_loader_request(request: Request) -> dict[str, Any]:
    """Parse the legacy multipart loader contract into a normalized payload."""

    form = request.form
    files = request.files
    block_map: dict[int, dict[str, Any]] = {}

    for key in form.keys():
        value = form.get(key)
        if value is None:
            continue

        if (match := BLOCK_ID_RE.match(key)):
            block_no = int(match.group(1))
            block_map.setdefault(block_no, _new_block(block_no))
            continue

        if (match := BLOCK_TYPE_RE.match(key)):
            block_no = int(match.group(1))
            block_map.setdefault(block_no, _new_block(block_no))
            block_map[block_no]["blockType"] = value.strip()
            continue

        if (match := TEXT_RE.match(key)):
            block_no = int(match.group(1))
            text_no = int(match.group(2))
            block = block_map.setdefault(block_no, _new_block(block_no))
            content = value.strip()
            if content:
                block["texts"][text_no] = {"textNo": text_no, "content": content}
            continue

        if (match := IMG_CAP_RE.match(key)):
            block_no = int(match.group(1))
            image_no = int(match.group(2))
            block = block_map.setdefault(block_no, _new_block(block_no))
            image = block["images"].setdefault(image_no, {"imageNo": image_no, "caption": "", "file": None})
            image["caption"] = value.strip()
            continue

        if (match := VIDEO_CAP_RE.match(key)):
            block_no = int(match.group(1))
            video_no = int(match.group(2))
            block = block_map.setdefault(block_no, _new_block(block_no))
            video = block["videos"].setdefault(video_no, {"videoNo": video_no, "caption": "", "file": None})
            video["caption"] = value.strip()
            continue

    for key in files.keys():
        storage = files.get(key)
        if storage is None:
            continue

        if (match := IMG_FILE_RE.match(key)):
            block_no = int(match.group(1))
            image_no = int(match.group(2))
            block = block_map.setdefault(block_no, _new_block(block_no))
            image = block["images"].setdefault(image_no, {"imageNo": image_no, "caption": "", "file": None})
            if storage.filename:
                image["file"] = storage
            continue

        if (match := VIDEO_FILE_RE.match(key)):
            block_no = int(match.group(1))
            video_no = int(match.group(2))
            block = block_map.setdefault(block_no, _new_block(block_no))
            video = block["videos"].setdefault(video_no, {"videoNo": video_no, "caption": "", "file": None})
            if storage.filename:
                video["file"] = storage
            continue

    blocks: list[dict[str, Any]] = []
    for block_no in sorted(block_map):
        block = block_map[block_no]
        blocks.append(
            {
                "blockNo": block_no,
                "blockType": block["blockType"],
                "texts": [block["texts"][idx] for idx in sorted(block["texts"])],
                "images": [
                    item for idx, item in sorted(block["images"].items())
                    if item["file"] is not None or item["caption"]
                ],
                "videos": [
                    item for idx, item in sorted(block["videos"].items())
                    if item["file"] is not None or item["caption"]
                ],
            }
        )

    return {
        "project": {
            "mode": "new" if (form.get("project_select") or "").strip() == "new" else "existing",
            "projectId": None if (form.get("project_select") or "").strip() == "new" else _none_if_blank(form.get("project_select")),
            "code": _none_if_blank(form.get("code")),
            "name": _none_if_blank(form.get("name")),
            "year": _coerce_int(form.get("year")),
            "client": _none_if_blank(form.get("client")),
            "collaborators": _none_if_blank(form.get("collaborators")),
            "confidential": _parse_bool(form.get("confidential")),
        },
        "task": {
            "name": _none_if_blank(form.get("task_name")),
            "year": _coerce_int(form.get("task_year")),
            "visibilityId": _coerce_int(form.get("visibility_id")),
            "categoryId": _coerce_int(form.get("category_id")),
            "externalLink": _none_if_blank(form.get("external_link")),
            "enableRag": _parse_bool(form.get("enable_rag")),
        },
        "people": [_coerce_int(raw) for raw in form.getlist("person_ids") if _coerce_int(raw) is not None],
        "thumbnail": files.get("thumbnail"),
        "blocks": blocks,
    }


def validate_loader_payload(payload: dict[str, Any], *, for_preview: bool = False) -> None:
    """Validate the normalized loader payload before preview or persistence."""

    fields: dict[str, str] = {}
    project = payload["project"]
    task = payload["task"]
    blocks = payload["blocks"]

    if not for_preview:
        if not task["name"]:
            fields["task_name"] = "Required."
        if task["year"] is None:
            fields["task_year"] = "Required."
        if task["categoryId"] is None:
            fields["category_id"] = "Required."
        elif db.session.get(Category, task["categoryId"]) is None:
            fields["category_id"] = "Unknown category."
        if task["visibilityId"] is None:
            fields["visibility_id"] = "Required."
        elif db.session.get(Visibility, task["visibilityId"]) is None:
            fields["visibility_id"] = "Unknown visibility."
        thumbnail = payload["thumbnail"]
        if thumbnail is None or not getattr(thumbnail, "filename", ""):
            fields["thumbnail"] = "Required."
    elif task["categoryId"] is not None and db.session.get(Category, task["categoryId"]) is None:
        fields["category_id"] = "Unknown category."
    elif task["visibilityId"] is not None and db.session.get(Visibility, task["visibilityId"]) is None:
        fields["visibility_id"] = "Unknown visibility."

    if project["mode"] == "new":
        if not project["code"]:
            fields["code"] = "Required for new projects."
        elif not for_preview and db.session.get(Project, project["code"]) is not None:
            fields["code"] = "Project code already exists."
        if not project["name"]:
            fields["name"] = "Required for new projects."
        if project["year"] is None:
            fields["year"] = "Required for new projects."
    else:
        if not project["projectId"]:
            fields["project_select"] = "Required."
        elif not for_preview and db.session.get(Project, project["projectId"]) is None:
            fields["project_select"] = "Unknown project."

    if not blocks and not task["externalLink"] and not for_preview:
        fields["blocks"] = "Provide at least one block or an external link."

    for person_id in payload["people"]:
        if person_id is None or db.session.get(User, person_id) is None:
            fields["person_ids"] = "One or more selected users do not exist."
            break

    for block in blocks:
        if block["blockType"] not in ALLOWED_BLOCK_TYPES:
            fields[f"blocks[{block['blockNo']}][blockType]"] = "Unsupported block type."

        for image in block["images"]:
            if not for_preview and image["caption"] and image["file"] is None:
                fields[f"blocks[{block['blockNo']}][images][{image['imageNo']}][file]"] = "Missing file."

        for video in block["videos"]:
            if not for_preview and video["caption"] and video["file"] is None:
                fields[f"blocks[{block['blockNo']}][videos][{video['videoNo']}][file]"] = "Missing file."

    if fields:
        raise LoaderValidationError(fields)


def create_task_from_loader(payload: dict[str, Any], *, auto_commit: bool = True) -> dict[str, Any]:
    """Persist a production loader payload into projects, tasks, blocks, and media."""

    validate_loader_payload(payload, for_preview=False)

    project = None
    task = None
    task_folder = None

    try:
        if payload["project"]["mode"] == "new":
            project = create_project(
                project_id=payload["project"]["code"],
                name=payload["project"]["name"],
                year=payload["project"]["year"],
                client=payload["project"]["client"],
                collaborators=payload["project"]["collaborators"],
                confidential=payload["project"]["confidential"],
                auto_commit=False,
            )
            project_id = project.project_id
        else:
            project = db.session.get(Project, payload["project"]["projectId"])
            project_id = project.project_id

        task = create_task(
            project_id=project_id,
            visibility_id=payload["task"]["visibilityId"],
            category_id=payload["task"]["categoryId"],
            task_year=payload["task"]["year"],
            name=payload["task"]["name"],
            link=payload["task"]["externalLink"],
            enable_rag=payload["task"].get("enableRag", False),
            auto_commit=False,
        )

        for person_id in payload["people"]:
            user = db.session.get(User, person_id)
            create_user_task(user, task, auto_commit=False)

        task_folder = generate_path(task)
        create_thumbnail(payload["thumbnail"], task)

        for block_data in payload["blocks"]:
            block = create_block(
                task=task,
                block_no=block_data["blockNo"],
                block_type=block_data["blockType"],
                auto_commit=False,
            )
            _persist_block_children(task, block, block_data)

        mark_rag_refresh_needed(task.project_id, task.task_no)
        if auto_commit:
            db.session.commit()

        result = {
            "projectId": task.project_id,
            "taskNo": task.task_no,
            "taskUrl": f"/projects/{task.project_id}/{task.task_no}",
            "hasLocalContent": bool(payload["blocks"]),
            "task": serialize_loader_task(task, project),
        }
        if not auto_commit:
            result["_taskFolder"] = task_folder
        return result
    except Exception:
        db.session.rollback()
        if task_folder and task_folder.exists():
            shutil.rmtree(task_folder, ignore_errors=True)
        raise


def build_preview_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Create preview media and return the preview content payload."""

    validate_loader_payload(payload, for_preview=True)

    preview_id = create_preview_id()
    get_preview_folder(preview_id)
    content: list[dict[str, Any]] = []

    for block_data in payload["blocks"]:
        images_with_captions: list[dict[str, str]] = []
        videos_with_captions: list[dict[str, str]] = []

        for image in block_data["images"]:
            if image["file"] is None:
                production_media = image.get("productionMedia")
                if isinstance(production_media, dict) and production_media.get("url"):
                    images_with_captions.append(
                        {
                            "src": str(production_media["url"]),
                            "caption": image["caption"],
                        }
                    )
                continue
            filename = _build_media_filename(block_data["blockNo"], image["imageNo"], "webp")
            filename = save_preview_image(image["file"], preview_id, filename, converter=IMAGE_CONVERTER).name
            images_with_captions.append(
                {
                    "src": build_preview_asset_url(preview_id, filename),
                    "caption": image["caption"],
                }
            )

        for video in block_data["videos"]:
            if video["file"] is None:
                production_media = video.get("productionMedia")
                if isinstance(production_media, dict) and production_media.get("url"):
                    videos_with_captions.append(
                        {
                            "src": str(production_media["url"]),
                            "caption": video["caption"],
                        }
                    )
                continue
            filename = _build_media_filename(block_data["blockNo"], video["videoNo"], "mp4")
            save_preview_video(video["file"], preview_id, filename)
            videos_with_captions.append(
                {
                    "src": build_preview_asset_url(preview_id, filename),
                    "caption": video["caption"],
                }
            )

        content.append(
            {
                "blockNo": block_data["blockNo"],
                "type": block_data["blockType"],
                "images": [entry["src"] for entry in images_with_captions],
                "captions": [entry["caption"] for entry in images_with_captions],
                "imagesWithCaptions": images_with_captions,
                "texts": [text["content"] for text in block_data["texts"]],
                "videosWithCaptions": videos_with_captions,
            }
        )

    return {
        "previewId": preview_id,
        "name": payload["task"]["name"] or payload["project"]["name"] or "Preview",
        "summary": None,
        "content": content,
    }



def build_preview_payload_from_draft(draft: Draft) -> dict[str, Any]:
    """Create a preview payload from a saved Draft snapshot and staged Draft Media."""

    with ExitStack() as stack:
        result = build_preview_payload(_draft_to_loader_payload(draft, stack))
        thumbnail = (draft.payload_json or {}).get("thumbnail")
        storage = _draft_media_ref_to_file_storage(thumbnail, stack)
        folder = get_preview_folder(result["previewId"])
        if storage is not None:
            install_thumbnail(storage, folder)
        elif isinstance(thumbnail, dict) and thumbnail.get("productionMedia"):
            source = generate_path(_get_edit_source_task(draft))
            for filename in THUMBNAIL_FILES:
                if (source / filename).exists():
                    shutil.copy2(source / filename, folder / filename)
        if (folder / "thumbnail.webp").exists():
            result["thumbnailUrl"] = build_preview_asset_url(result["previewId"], "thumbnail.webp")
        if (folder / "thumbnail.mp4").exists():
            result["thumbnailVideoUrl"] = build_preview_asset_url(result["previewId"], "thumbnail.mp4")
        if (folder / "thumbnail.gif").exists():
            result["thumbnailUrl"] = build_preview_asset_url(result["previewId"], "thumbnail.gif")
            result["thumbnailPosterUrl"] = build_preview_asset_url(result["previewId"], "thumbnail.png")
        return result


def publish_draft_as_task(draft_id: int) -> dict[str, Any]:
    """Publish an Active Draft into production."""

    draft = get_draft(draft_id)
    if draft.status != DRAFT_STATUS_ACTIVE:
        raise LoaderValidationError({"draft": "Only active drafts can be published."})

    if draft.intent == DRAFT_INTENT_EDIT_TASK:
        return _publish_edit_draft_as_task(draft)

    if draft.intent != DRAFT_INTENT_CREATE_TASK:
        raise LoaderValidationError({"draft": "Unsupported draft intent."})

    task_folder = None

    try:
        with ExitStack() as stack:
            result = create_task_from_loader(_draft_to_loader_payload(draft, stack), auto_commit=False)
        task_folder = result.pop("_taskFolder", None)

        draft.status = DRAFT_STATUS_PUBLISHED
        draft.published_project_id = result["projectId"]
        draft.published_task_no = result["taskNo"]
        draft.updated_at = datetime.now(timezone.utc)
        mark_rag_refresh_needed(result["projectId"], result["taskNo"])
        db.session.commit()
        return result
    except Exception:
        db.session.rollback()
        if task_folder and task_folder.exists():
            shutil.rmtree(task_folder, ignore_errors=True)
        raise


def _publish_edit_draft_as_task(draft: Draft) -> dict[str, Any]:
    task = _get_edit_source_task(draft)
    payload = draft.payload_json or {}
    _validate_edit_draft_payload(payload)

    old_task_folder = generate_path(task)
    file_backups: list[tuple[Any, Any]] = []

    try:
        with ExitStack() as stack:
            task.name = str(payload.get("taskName") or "").strip()
            task.task_year = _coerce_int(payload.get("taskYear"))
            task.visibility_id = _coerce_int(payload.get("visibilityId"))
            task.category_id = _coerce_int(payload.get("categoryId"))
            task.link = _none_if_blank(payload.get("externalLink"))
            task.enable_rag = _parse_bool(payload.get("enableRag"))
            task_folder = generate_path(task)
            task_folder.mkdir(parents=True, exist_ok=True)

            _sync_edit_thumbnail(task, old_task_folder, payload.get("thumbnail"), stack, file_backups)
            _replace_task_people(task, payload.get("selectedPeople") or [])
            _replace_task_blocks(task, old_task_folder, payload.get("blocks") or [], stack, file_backups)

        draft.status = DRAFT_STATUS_PUBLISHED
        draft.published_project_id = task.project_id
        draft.published_task_no = task.task_no
        draft.updated_at = datetime.now(timezone.utc)
        mark_rag_refresh_needed(task.project_id, task.task_no)
        db.session.commit()
        _discard_file_backups(file_backups)
        return {
            "projectId": task.project_id,
            "taskNo": task.task_no,
            "taskUrl": f"/projects/{task.project_id}/{task.task_no}",
            "hasLocalContent": bool(payload.get("blocks")),
            "task": serialize_loader_task(task, task.project),
        }
    except Exception:
        db.session.rollback()
        _restore_file_backups(file_backups)
        raise

def _get_edit_source_task(draft: Draft) -> Task:
    if draft.source_project_id is None or draft.source_task_no is None:
        raise LoaderValidationError({"draft": "Edit draft is missing its source task."})

    task = db.session.get(Task, (draft.source_project_id, draft.source_task_no))
    if task is None:
        raise LoaderValidationError({"draft": "Source task no longer exists."})
    return task


def _validate_edit_draft_payload(payload: dict[str, Any]) -> None:
    fields: dict[str, str] = {}

    if not _none_if_blank(payload.get("taskName")):
        fields["taskName"] = "Required."
    if _coerce_int(payload.get("taskYear")) is None:
        fields["taskYear"] = "Required."

    category_id = _coerce_int(payload.get("categoryId"))
    if category_id is None or db.session.get(Category, category_id) is None:
        fields["categoryId"] = "Unknown category."

    visibility_id = _coerce_int(payload.get("visibilityId"))
    if visibility_id is None or db.session.get(Visibility, visibility_id) is None:
        fields["visibilityId"] = "Unknown visibility."

    if not _has_media_ref(payload.get("thumbnail")):
        fields["thumbnail"] = "Required."

    people = payload.get("selectedPeople") or []
    for person_id in people:
        coerced = _coerce_int(person_id)
        if coerced is None or db.session.get(User, coerced) is None:
            fields["selectedPeople"] = "One or more selected users do not exist."
            break

    blocks = payload.get("blocks") or []
    if not blocks and not _none_if_blank(payload.get("externalLink")):
        fields["blocks"] = "Provide at least one block or an external link."

    for block_index, block in enumerate(blocks):
        if str(block.get("type") or "") not in ALLOWED_BLOCK_TYPES:
            fields[f"blocks[{block_index}][type]"] = "Unsupported block type."
        for media_kind in ("images", "videos"):
            for media_index, media_item in enumerate(block.get(media_kind) or []):
                if not _has_media_ref(media_item) and str(media_item.get("caption") or "").strip():
                    fields[f"blocks[{block_index}][{media_kind}][{media_index}]"] = "Missing media."

    if fields:
        raise LoaderValidationError(fields)


def _replace_task_people(task: Task, people: list[Any]) -> None:
    for link in list(task.user_tasks):
        db.session.delete(link)
    db.session.flush()

    for person_id in people:
        user = db.session.get(User, _coerce_int(person_id))
        create_user_task(user, task, auto_commit=False)


def _replace_task_blocks(task: Task, old_task_folder, blocks: list[dict[str, Any]], stack: ExitStack, file_backups: list[tuple[Any, Any]]) -> None:
    for block in list(task.blocks):
        db.session.delete(block)
    db.session.flush()

    for block_no, block_data in enumerate(blocks):
        block = create_block(task=task, block_no=block_no, block_type=str(block_data.get("type") or ""), auto_commit=False)
        for text_no, text in enumerate(block_data.get("texts") or []):
            content = str(text).strip()
            if content:
                create_text(block, text_no, content, auto_commit=False)

        for image_no, image in enumerate(block_data.get("images") or []):
            filename = _sync_edit_media_file(task, old_task_folder, image, block_no, image_no, "webp", stack, file_backups)
            if filename is not None:
                create_image(block, image_no, filename, str(image.get("caption") or "").strip(), auto_commit=False)

        for video_no, video in enumerate(block_data.get("videos") or []):
            filename = _sync_edit_media_file(task, old_task_folder, video, block_no, video_no, "mp4", stack, file_backups)
            if filename is not None:
                create_video(block, video_no, filename, str(video.get("caption") or "").strip(), auto_commit=False)


def _sync_edit_thumbnail(task: Task, old_task_folder, value: Any, stack: ExitStack, file_backups: list[tuple[Any, Any]]) -> None:
    if not isinstance(value, dict):
        return

    if value.get("productionMedia"):
        for filename in THUMBNAIL_FILES:
            if (old_task_folder / filename).exists():
                _copy_production_media(old_task_folder, generate_path(task), filename, filename, file_backups)
            else:
                # A reused historical task folder may still contain an old video.
                destination = generate_path(task) / filename
                if destination.exists():
                    _backup_file_for_rollback(destination, file_backups)
                    destination.unlink()
        return

    storage = _draft_media_ref_to_file_storage(value, stack)
    if storage is not None:
        for filename in THUMBNAIL_FILES:
            _backup_file_for_rollback(generate_path(task) / filename, file_backups)
        create_thumbnail(storage, task)


def _sync_edit_media_file(
    task: Task,
    old_task_folder,
    item: dict[str, Any],
    block_no: int,
    item_no: int,
    extension: str,
    stack: ExitStack,
    file_backups: list[tuple[Any, Any]],
) -> str | None:
    if not isinstance(item, dict):
        return None

    production_media = item.get("productionMedia")
    filename = _build_media_filename(block_no, item_no, extension)
    if isinstance(production_media, dict):
        source_filename = str(production_media.get("filename") or "")
        if extension == "webp" and source_filename.lower().endswith(".gif"):
            filename = _build_media_filename(block_no, item_no, "gif")
        return _copy_production_media(old_task_folder, generate_path(task), source_filename, filename, file_backups)

    storage = _draft_media_ref_to_file_storage(item, stack)
    if storage is None:
        return None

    if extension == "webp":
        filename = _build_media_filename(block_no, item_no, image_upload_extension(storage))
        dest_path = generate_path(task) / filename
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        _backup_file_for_rollback(dest_path, file_backups)
        IMAGE_CONVERTER.convert_upload_to_webp(storage, dest_path)
        return filename

    _backup_file_for_rollback(generate_path(task) / filename, file_backups)
    save_video_file(task, storage, filename)
    return filename


def _copy_production_media(old_task_folder, new_task_folder, source_filename: str, dest_filename: str, file_backups: list[tuple[Any, Any]]) -> str:
    if not source_filename:
        raise LoaderValidationError({"media": "Production media reference is missing a filename."})

    source_path = old_task_folder / source_filename
    dest_path = new_task_folder / dest_filename
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if not source_path.exists():
        raise LoaderValidationError({"media": "Production media file does not exist."})
    if source_path.resolve() != dest_path.resolve():
        _backup_file_for_rollback(dest_path, file_backups)
        shutil.copy2(source_path, dest_path)
    return dest_filename


def _backup_file_for_rollback(path, file_backups: list[tuple[Any, Any]]) -> None:
    if any(existing_path == path for existing_path, _ in file_backups):
        return

    if path.exists():
        backup_path = path.with_name(f".{path.name}.{uuid4().hex}.rollback")
        shutil.copy2(path, backup_path)
        file_backups.append((path, backup_path))
    else:
        file_backups.append((path, None))


def _restore_file_backups(file_backups: list[tuple[Any, Any]]) -> None:
    for path, backup_path in reversed(file_backups):
        if backup_path is None:
            if path.exists():
                path.unlink()
            continue

        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup_path, path)
        backup_path.unlink(missing_ok=True)


def _discard_file_backups(file_backups: list[tuple[Any, Any]]) -> None:
    for _, backup_path in file_backups:
        if backup_path is not None:
            backup_path.unlink(missing_ok=True)


def _has_media_ref(value: Any) -> bool:
    return isinstance(value, dict) and (isinstance(value.get("draftMedia"), dict) or isinstance(value.get("productionMedia"), dict))


def _draft_to_loader_payload(draft: Draft, stack: ExitStack) -> dict[str, Any]:
    payload = draft.payload_json or {}
    blocks: list[dict[str, Any]] = []

    for block_no, block in enumerate(payload.get("blocks") or []):
        blocks.append(
            {
                "blockNo": block_no,
                "blockType": str(block.get("type") or ""),
                "texts": [
                    {"textNo": text_no, "content": str(text).strip()}
                    for text_no, text in enumerate(block.get("texts") or [])
                    if str(text).strip()
                ],
                "images": [
                    item
                    for image_no, image in enumerate(block.get("images") or [])
                    if (item := _draft_media_item_to_loader_item(image, image_no, stack)) is not None
                ],
                "videos": [
                    item
                    for video_no, video in enumerate(block.get("videos") or [])
                    if (item := _draft_media_item_to_loader_item(video, video_no, stack)) is not None
                ],
            }
        )

    return {
        "project": {
            "mode": "new" if payload.get("projectMode") == "new" else "existing",
            "projectId": _none_if_blank(payload.get("projectSelect")),
            "code": _none_if_blank(payload.get("projectCode")),
            "name": _none_if_blank(payload.get("projectName")),
            "year": _coerce_int(payload.get("projectYear")),
            "client": _none_if_blank(payload.get("projectClient")),
            "collaborators": _none_if_blank(payload.get("projectCollaborators")),
            "confidential": bool(payload.get("projectConfidential")),
        },
        "task": {
            "name": _none_if_blank(payload.get("taskName")),
            "year": _coerce_int(payload.get("taskYear")),
            "visibilityId": _coerce_int(payload.get("visibilityId")),
            "categoryId": _coerce_int(payload.get("categoryId")),
            "externalLink": _none_if_blank(payload.get("externalLink")),
            "enableRag": _parse_bool(payload.get("enableRag")),
        },
        "people": [_coerce_int(value) for value in payload.get("selectedPeople") or [] if _coerce_int(value) is not None],
        "thumbnail": _draft_media_ref_to_file_storage(payload.get("thumbnail"), stack),
        "blocks": blocks,
    }


def _draft_media_item_to_loader_item(item: dict[str, Any], item_no: int, stack: ExitStack) -> dict[str, Any] | None:
    caption = str(item.get("caption") or "").strip()
    file_storage = _draft_media_ref_to_file_storage(item, stack)
    production_media = item.get("productionMedia") if isinstance(item.get("productionMedia"), dict) else None

    if file_storage is None and production_media is None and not caption:
        return None

    return {
        "imageNo": item_no,
        "videoNo": item_no,
        "caption": caption,
        "file": file_storage,
        "productionMedia": production_media,
    }


def _draft_media_ref_to_file_storage(value: Any, stack: ExitStack) -> FileStorage | None:
    if not isinstance(value, dict):
        return None

    media_ref = value.get("draftMedia")
    if not isinstance(media_ref, dict):
        return None

    media_id = _coerce_int(media_ref.get("draftMediaId"))
    if media_id is None:
        return None

    media, path = get_draft_media(media_id)
    stream = stack.enter_context(path.open("rb"))
    storage = FileStorage(
        stream=stream,
        filename=media.filename,
        content_type=media.content_type,
    )
    if path.name.startswith("thumbnail-") and path.with_suffix(".png" if path.suffix == ".gif" else ".webp").exists():
        storage.prepared_thumbnail_path = path
    return storage


def serialize_loader_task(task: Task, project: Project) -> dict[str, Any]:
    """Serialize a task created through the loader API."""

    return {
        "projectId": task.project_id,
        "taskNo": task.task_no,
        "taskYear": task.task_year,
        "name": task.name,
        "externalLink": task.link,
        "enableRag": task.enable_rag,
        "project": {
            "projectId": project.project_id,
            "name": project.name,
            "year": project.year,
            "client": project.client,
            "collaborators": project.collaborators,
            "confidential": project.confidential,
        },
        "content": serialize_task_content(task),
    }


def _persist_block_children(task: Task, block: Block, block_data: dict[str, Any]) -> None:
    for text in block_data["texts"]:
        create_text(block, text["textNo"], text["content"], auto_commit=False)

    for image in block_data["images"]:
        if image["file"] is None:
            continue
        filename = _build_media_filename(block_data["blockNo"], image["imageNo"], "webp")
        dest_path = generate_path(task) / filename
        filename = IMAGE_CONVERTER.convert_upload_to_webp(image["file"], dest_path).name
        create_image(block, image["imageNo"], filename, image["caption"], auto_commit=False)

    for video in block_data["videos"]:
        if video["file"] is None:
            continue
        filename = _build_media_filename(block_data["blockNo"], video["videoNo"], "mp4")
        save_video_file(task, video["file"], filename)
        create_video(block, video["videoNo"], filename, video["caption"], auto_commit=False)


def _build_media_filename(block_no: int, item_no: int, extension: str) -> str:
    return f"{block_no:02d}{_index_to_suffix(item_no)}.{extension}"


def _index_to_suffix(index: int) -> str:
    return chr(ord("a") + index)


def _coerce_int(value: Any) -> int | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _none_if_blank(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _parse_bool(value: Any) -> bool:
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _new_block(block_no: int) -> dict[str, Any]:
    return {
        "blockNo": block_no,
        "blockType": "",
        "texts": {},
        "images": {},
        "videos": {},
    }
