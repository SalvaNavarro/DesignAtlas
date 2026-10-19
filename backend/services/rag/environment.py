"""Ownership and development retrieval boundaries for the shared Search index."""
import json
from pathlib import Path

from flask import current_app

from backend.services.rag.azure_policy import AzurePolicyError


def assert_index_writer() -> None:
    """Only the explicitly enabled production worker may mutate Search."""
    if (current_app.config.get("RAG_ENVIRONMENT") != "production"
            or current_app.config.get("RAG_INDEX_WRITER_ENABLED") is not True):
        raise AzurePolicyError("Index writes require the explicitly enabled production RAG worker.")


def retrieval_task() -> tuple[str, int] | None:
    """Scope Azure retrieval to the imported tester outside production."""
    environment = current_app.config.get("RAG_ENVIRONMENT", "development")
    if environment == "production":
        return None
    if environment not in {"local", "development"}:
        raise AzurePolicyError("Unknown RAG_ENVIRONMENT.")
    try:
        state_path = Path(current_app.config["RAG_TESTER_STATE_PATH"])
        if state_path.with_suffix(".lock").exists():
            raise ValueError("Tester import in progress or awaiting recovery")
        state = json.loads(state_path.read_text(encoding="utf-8"))
        project_id, task_no = state["project_id"], state["task_no"]
        if not isinstance(project_id, str) or not project_id or type(task_no) is not int or task_no < 0:
            raise ValueError("Invalid task identity")
        if state.get("version") != 1:
            raise ValueError("Unsupported tester state")
        return project_id, task_no
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise AzurePolicyError("Import RAG Tester before querying RAG in local/development.") from exc


def assert_keyword_retrieval_ready() -> None:
    """Search all Production Tasks, but pause while a tester import is in progress."""
    environment = current_app.config.get("RAG_ENVIRONMENT", "development")
    if environment == "production":
        return
    if environment not in {"local", "development"}:
        raise AzurePolicyError("Unknown RAG_ENVIRONMENT.")
    state_path = Path(current_app.config["RAG_TESTER_STATE_PATH"])
    if state_path.with_suffix(".lock").exists():
        raise AzurePolicyError("Tester import in progress or awaiting recovery")
