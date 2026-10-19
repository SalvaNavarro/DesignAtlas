"""Track production content that needs a later RAG refresh."""

from __future__ import annotations

from datetime import datetime, timezone

from backend.extensions import db
from backend.models import RagRefreshMarker

RAG_REFRESH_STATUS_NEEDED = "needed"


def mark_rag_refresh_needed(project_id: str, task_no: int) -> RagRefreshMarker:
    """Record that a Production Task should be refreshed into RAG later."""

    marker = db.session.get(RagRefreshMarker, (project_id, task_no))
    if marker is None:
        marker = RagRefreshMarker(project_id=project_id, task_no=task_no)
        db.session.add(marker)

    marker.status = RAG_REFRESH_STATUS_NEEDED
    marker.marked_at = datetime.now(timezone.utc)
    return marker