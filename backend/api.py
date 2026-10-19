"""
Creates the API endpoints that will serve JSON to the frontend.

This module might need to be placed under routes/ and split into different parts, as it grows.
"""

from __future__ import annotations

from dataclasses import dataclass

from flask import Blueprint, current_app, request, send_file
from sqlalchemy import func, select

from backend.extensions import db
from backend.models import Category, Project, Task, User, Visibility
from backend.services.drafts import (
    DraftMediaNotFoundError,
    DraftNotFoundError,
    DraftValidationError,
    SourceTaskNotFoundError,
    TaskAlreadyDeletedError,
    TaskDeleteConfirmationError,
    create_draft,
    discard_draft,
    get_draft,
    get_draft_media,
    list_active_drafts,
    list_editable_tasks,
    open_edit_draft,
    serialize_draft,
    serialize_editable_task,
    soft_delete_task,
    update_draft,
)
from backend.services.content_blocks import serialize_task_content, serialize_task_thumbnail
from backend.services.loader import (
    LoaderValidationError,
    build_preview_payload,
    build_preview_payload_from_draft,
    create_task_from_loader,
    parse_loader_request,
    publish_draft_as_task,
)
from backend.services.rag.retrievers import RagBackendUnavailable
from backend.services.rag.service import answer_question

api_bp = Blueprint("api", __name__, url_prefix="/api")


@dataclass(frozen=True)
class TaskPaginationParams:
    limit: int
    offset: int


class TaskPaginationValidationError(ValueError):
    def __init__(self, field: str):
        self.field = field
        super().__init__(f"Invalid pagination parameter: {field} must be a non-negative integer.")


@api_bp.get("/health")
def health():
    return {"status": "ok"}


def legacy_health():
    return {"status": "ok"}


def register_legacy_health_route(app) -> None:
    app.add_url_rule("/health", endpoint="legacy_health", view_func=legacy_health, methods=["GET"])


@api_bp.get("/loader/options")
def loader_options():
    if error_response := _require_loader_password():
        return error_response

    projects = db.session.scalars(select(Project).order_by(Project.project_id.asc())).all()
    categories = db.session.scalars(select(Category).order_by(Category.category_id.asc())).all()
    visibilities = db.session.scalars(select(Visibility).order_by(Visibility.visibility_id.asc())).all()
    users = db.session.scalars(
        select(User)
        .where(User.active.is_(True))
        .order_by(User.user_id.asc())
    ).all()

    return {
        "projects": [
            {
                "projectId": project.project_id,
                "name": project.name,
                "year": project.year,
                "client": project.client,
                "collaborators": project.collaborators,
                "confidential": project.confidential,
            }
            for project in projects
        ],
        "categories": [
            {"categoryId": category.category_id, "name": category.name}
            for category in categories
        ],
        "visibility": [
            {"visibilityId": visibility.visibility_id, "name": visibility.name}
            for visibility in visibilities
        ],
        "users": [
            {
                "userId": user.user_id,
                "name": user.name,
                "surname": user.surname,
                "portrait": user.portrait,
            }
            for user in users
        ],
    }

@api_bp.get("/categories")
def list_categories():
    categories = db.session.scalars(select(Category).order_by(Category.name.asc())).all()
    return {
        "categories": [
            {"categoryId": category.category_id, "name": category.name}
            for category in categories
        ]
    }


@api_bp.get("/loader/tasks")
def loader_editable_tasks():
    if error_response := _require_loader_password():
        return error_response

    query = request.args.get("query", "")
    return {"tasks": [serialize_editable_task(task) for task in list_editable_tasks(query)]}


@api_bp.post("/loader/tasks/<project_id>/<int:task_no>/draft")
def open_loader_edit_draft(project_id: str, task_no: int):
    if error_response := _require_loader_password():
        return error_response

    try:
        draft, created = open_edit_draft(project_id, task_no)
        return serialize_draft(draft), 201 if created else 200
    except SourceTaskNotFoundError:
        return {"error": "not_found", "message": "Task not found."}, 404


@api_bp.delete("/loader/tasks/<project_id>/<int:task_no>")
def delete_loader_task(project_id: str, task_no: int):
    if error_response := _require_loader_password():
        return error_response

    payload = request.get_json(silent=True) or {}
    confirmation_name = str(payload.get("confirmationName") or "")

    try:
        task = soft_delete_task(project_id, task_no, confirmation_name)
        return {"projectId": task.project_id, "taskNo": task.task_no, "deleted": True}
    except SourceTaskNotFoundError:
        return {"error": "not_found", "message": "Task not found."}, 404
    except TaskAlreadyDeletedError:
        return {"error": "already_deleted", "message": "Task has already been deleted."}, 409
    except TaskDeleteConfirmationError:
        return {
            "error": "validation_error",
            "message": "Task name confirmation did not match.",
            "fields": {"confirmationName": "Must match the task name exactly."},
        }, 400

@api_bp.get("/loader/drafts")
def loader_drafts():
    if error_response := _require_loader_password():
        return error_response

    return {"drafts": [serialize_draft(draft) for draft in list_active_drafts()]}


@api_bp.post("/loader/drafts")
def create_loader_draft():
    if error_response := _require_loader_password():
        return error_response

    try:
        return serialize_draft(create_draft(_draft_request_payload(), request.files)), 201
    except DraftValidationError as exc:
        return _draft_validation_error_response(exc)


@api_bp.put("/loader/drafts/<int:draft_id>")
def update_loader_draft(draft_id: int):
    if error_response := _require_loader_password():
        return error_response

    try:
        return serialize_draft(update_draft(draft_id, _draft_request_payload(), request.files))
    except DraftNotFoundError:
        return {"error": "not_found", "message": "Draft not found."}, 404
    except DraftValidationError as exc:
        return _draft_validation_error_response(exc)


@api_bp.post("/loader/drafts/<int:draft_id>/discard")
def discard_loader_draft(draft_id: int):
    if error_response := _require_loader_password():
        return error_response

    try:
        return serialize_draft(discard_draft(draft_id))
    except DraftNotFoundError:
        return {"error": "not_found", "message": "Draft not found."}, 404
    except DraftValidationError as exc:
        return _draft_validation_error_response(exc)


@api_bp.post("/loader/drafts/<int:draft_id>/preview")
def preview_loader_draft(draft_id: int):
    if error_response := _require_loader_password():
        return error_response

    try:
        return build_preview_payload_from_draft(get_draft(draft_id))
    except DraftNotFoundError:
        return {"error": "not_found", "message": "Draft not found."}, 404
    except LoaderValidationError as exc:
        return _validation_error_response(exc)
    except Exception as exc:
        return {"error": "preview_error", "message": str(exc)}, 500


@api_bp.post("/loader/drafts/<int:draft_id>/publish")
def publish_loader_draft(draft_id: int):
    if error_response := _require_loader_password():
        return error_response

    try:
        return publish_draft_as_task(draft_id), 201
    except DraftNotFoundError:
        return {"error": "not_found", "message": "Draft not found."}, 404
    except LoaderValidationError as exc:
        return _validation_error_response(exc)
    except Exception as exc:
        return {"error": "task_creation_error", "message": str(exc)}, 500


@api_bp.get("/loader/drafts/<int:draft_id>")
def get_loader_draft(draft_id: int):
    if error_response := _require_loader_password():
        return error_response

    try:
        return serialize_draft(get_draft(draft_id))
    except DraftNotFoundError:
        return {"error": "not_found", "message": "Draft not found."}, 404

@api_bp.get("/loader/draft-media/<int:draft_media_id>")
def get_loader_draft_media(draft_media_id: int):
    if error_response := _require_loader_password():
        return error_response

    try:
        media, path = get_draft_media(draft_media_id)
        if request.args.get("poster") == "1":
            poster = path.with_suffix(".png" if media.content_type == "image/gif" else ".webp")
            if not media.filename.startswith("thumbnail-") or not poster.exists():
                return {"error": "not_found", "message": "Poster not found."}, 404
            return send_file(poster, mimetype="image/png" if poster.suffix == ".png" else "image/webp")
        return send_file(path, mimetype=media.content_type, download_name=media.original_filename)
    except DraftMediaNotFoundError:
        return {"error": "not_found", "message": "Draft media not found."}, 404

@api_bp.get("/tasks")
def list_tasks():
    try:
        category_id = _parse_optional_non_negative_int_arg("category_id")
    except TaskPaginationValidationError as exc:
        return _pagination_validation_error(exc)

    task_query = select(Task).where(Task.deleted_at.is_(None))
    if category_id is not None:
        task_query = task_query.where(Task.category_id == category_id)

    if "limit" not in request.args and "offset" not in request.args:
        tasks = db.session.scalars(task_query.order_by(Task.project_id.asc(), Task.task_no.asc())).all()
        return {
            "tasks": [serialize_task_card(task) for task in tasks]
        }

    try:
        pagination = _parse_task_page_request()
    except TaskPaginationValidationError as exc:
        return _pagination_validation_error(exc)

    total = db.session.scalar(select(func.count()).select_from(task_query.subquery())) or 0
    tasks = db.session.scalars(
        task_query
        .order_by(Task.task_year.desc(), Task.project_id.asc(), Task.task_no.asc())
        .limit(pagination.limit)
        .offset(pagination.offset)
    ).all()

    return {
        "tasks": [serialize_task_card(task) for task in tasks],
        "total": total,
        "limit": pagination.limit,
        "offset": pagination.offset,
        "hasMore": pagination.offset + len(tasks) < total,
    }

@api_bp.get("/tasks/<project_id>/<int:task_no>")
def get_task(project_id: str, task_no: int):
    task = db.session.get(Task, (project_id, task_no))
    if task is None or task.deleted_at is not None:
        return {"error": "not_found", "message": "Task not found."}, 404

    return serialize_task_detail(task)


@api_bp.post("/preview")
def preview_task():
    if error_response := _require_loader_password():
        return error_response

    try:
        payload = parse_loader_request(request)
        return build_preview_payload(payload)
    except LoaderValidationError as exc:
        return _validation_error_response(exc)
    except Exception as exc:
        return {"error": "preview_error", "message": str(exc)}, 500


@api_bp.post("/tasks")
def create_task_route():
    if error_response := _require_loader_password():
        return error_response

    try:
        payload = parse_loader_request(request)
        return create_task_from_loader(payload), 201
    except LoaderValidationError as exc:
        return _validation_error_response(exc)
    except Exception as exc:
        return {"error": "task_creation_error", "message": str(exc)}, 500



@api_bp.post("/rag")
def query_rag():
    payload = request.get_json(silent=True) or {}
    raw_message = payload.get("message", "")
    if not isinstance(raw_message, str):
        return {
            "error": "validation_error",
            "message": "A non-empty string message is required.",
        }, 400

    message = raw_message.strip()
    if not message:
        return {
            "error": "validation_error",
            "message": "A non-empty message is required.",
        }, 400

    try:
        result = answer_question(message)
    except RagBackendUnavailable as exc:
        current_app.logger.warning("RAG request unavailable")
        return {
            "error": "rag_unavailable",
            "message": str(exc),
        }, 503

    citations = [citation.to_dict() for citation in result.citations]
    return {
        "answer": result.answer,
        "citations": citations,
        "project_ids": result.ordered_project_ids(),
        "retrieval": result.retrieval.to_dict() if result.retrieval else None,
        "generation": result.generation or {"status": "excerpts", "reason": None, "citation_numbers": []},
    }


def _parse_task_page_request() -> TaskPaginationParams:
    return TaskPaginationParams(
        limit=min(_parse_non_negative_int_arg("limit", default=24), 48),
        offset=_parse_non_negative_int_arg("offset", default=0),
    )


def _parse_non_negative_int_arg(name: str, default: int) -> int:
    raw_value = request.args.get(name)
    if raw_value is None:
        return default

    return _parse_non_negative_int(name, raw_value)


def _parse_optional_non_negative_int_arg(name: str) -> int | None:
    raw_value = request.args.get(name)
    if raw_value in (None, ""):
        return None

    return _parse_non_negative_int(name, raw_value)


def _parse_non_negative_int(name: str, raw_value: str) -> int:
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise TaskPaginationValidationError(name) from exc

    if value < 0:
        raise TaskPaginationValidationError(name)

    return value


def _pagination_validation_error(exc: TaskPaginationValidationError):
    return {
        "error": "validation_error",
        "message": str(exc),
    }, 400

def serialize_task_card(task: Task) -> dict:
    project = task.project
    category = task.category
    has_local_content = bool(task.blocks)
    return {
        "projectId": task.project_id,
        "taskNo": task.task_no,
        "taskYear": task.task_year,
        "name": task.name,
        "categoryId": category.category_id if category else None,
        "categoryName": category.name if category else None,
        **serialize_task_thumbnail(task),
        "link": task.link,
        "hasLocalContent": has_local_content,
        "projectName": project.name if project else None,
    }


def serialize_task_detail(task: Task) -> dict:
    project = task.project
    external_link = task.link.strip() if task.link else None
    team = [
        {
            "userId": user_task.user.user_id,
            "name": user_task.user.name,
            "surname": user_task.user.surname,
            "portrait": user_task.user.portrait,
        }
        for user_task in task.user_tasks
    ]
    return {
        "projectId": task.project_id,
        "taskNo": task.task_no,
        "taskYear": task.task_year,
        "name": task.name,
        **serialize_task_thumbnail(task),
        "externalLink": external_link,
        "hasLocalContent": bool(task.blocks),
        "project": {
            "projectId": project.project_id,
            "name": project.name,
            "year": project.year,
            "client": project.client,
            "collaborators": project.collaborators,
            "confidential": project.confidential,
        },
        "category": {
            "categoryId": task.category.category_id,
            "name": task.category.name,
        },
        "visibility": {
            "visibilityId": task.visibility.visibility_id,
            "name": task.visibility.name,
        },
        "team": team,
        "content": serialize_task_content(task),
    }



def _draft_request_payload() -> dict:
    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    return payload or {}


def _validation_error_response(exc: LoaderValidationError):
    return {
        "error": "validation_error",
        "message": exc.message,
        "fields": exc.fields,
    }, 400


def _draft_validation_error_response(exc: DraftValidationError):
    return {
        "error": "validation_error",
        "message": exc.message,
        "fields": exc.fields,
    }, 400


def _require_loader_password():
    expected_password = current_app.config.get("LOADER_PASSWORD", "")
    supplied_password = request.headers.get("X-Loader-Password", "")

    if supplied_password == expected_password:
        return None

    return {
        "error": "unauthorized",
        "message": "Loader password is required.",
    }, 401

