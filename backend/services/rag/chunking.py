"""Build searchable RAG chunks from current SQLAlchemy models."""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select, tuple_

from backend.extensions import db
from backend.models import Block, Image, Task, Text, Video
from backend.services.content_blocks import build_production_asset_url
from backend.services.rag.environment import assert_keyword_retrieval_ready
from backend.services.rag.types import RagChunk

CHUNK_SIZE = 800
CHUNK_OVERLAP = 80


def build_rag_chunks() -> list[RagChunk]:
    """Return Azure RAG chunks from tasks explicitly enabled for Azure participation."""

    return _build_chunks_for_task_query(
        select(Task)
        .where(Task.deleted_at.is_(None), Task.enable_rag.is_(True))
        .order_by(Task.project_id.asc(), Task.task_no.asc())
    )



def build_generation_chunks(task_ids: list[tuple[str, int]]) -> list[RagChunk]:
    """Load current approved content only for the small retrieved task set."""
    if not task_ids:
        return []
    return _build_chunks_for_task_query(
        select(Task).where(Task.deleted_at.is_(None), Task.enable_rag.is_(True),
                           tuple_(Task.project_id, Task.task_no).in_(task_ids))
        .execution_options(populate_existing=True)
        .order_by(Task.project_id.asc(), Task.task_no.asc())
    )


def build_keyword_retrieval_chunks() -> list[RagChunk]:
    """Return Keyword Retrieval chunks from all non-deleted Production Tasks."""

    assert_keyword_retrieval_ready()
    query = select(Task).where(Task.deleted_at.is_(None))
    return _build_chunks_for_task_query(query.order_by(Task.project_id.asc(), Task.task_no.asc()))


def _build_chunks_for_task_query(task_query) -> list[RagChunk]:
    tasks = db.session.scalars(task_query).all()

    chunks: list[RagChunk] = []
    for task in tasks:
        chunks.extend(_chunks_for_task(task))
    return chunks

def _chunks_for_task(task: Task) -> list[RagChunk]:
    blocks = db.session.scalars(
        select(Block)
        .where((Block.project_id == task.project_id) & (Block.task_no == task.task_no))
        .order_by(Block.block_no.asc())
    ).all()

    chunks: list[RagChunk] = []
    metadata_text = _task_metadata_text(task)
    if metadata_text:
        chunks.extend(
            _split_into_chunks(
                task=task,
                block_no=0,
                content_type="metadata",
                text=metadata_text,
            )
        )

    for block in blocks:
        chunks.extend(_chunks_for_block(task, block))

    return chunks


def _chunks_for_block(task: Task, block: Block) -> list[RagChunk]:
    chunks: list[RagChunk] = []

    texts = db.session.scalars(
        select(Text)
        .where(
            (Text.project_id == block.project_id)
            & (Text.task_no == block.task_no)
            & (Text.block_no == block.block_no)
        )
        .order_by(Text.text_no.asc())
    ).all()
    for text in texts:
        chunks.extend(
            _split_into_chunks(
                task=task,
                block_no=block.block_no,
                content_type="text",
                text=text.content,
                source_ordinal=text.text_no,
            )
        )

    images = db.session.scalars(
        select(Image)
        .where(
            (Image.project_id == block.project_id)
            & (Image.task_no == block.task_no)
            & (Image.block_no == block.block_no)
        )
        .order_by(Image.image_no.asc())
    ).all()
    for image in images:
        chunks.extend(
            _split_into_chunks(
                task=task,
                block_no=block.block_no,
                content_type="image_caption",
                text=image.caption,
                source_ordinal=image.image_no,
                asset_uri=build_production_asset_url(task, image.filename),
            )
        )

    videos = db.session.scalars(
        select(Video)
        .where(
            (Video.project_id == block.project_id)
            & (Video.task_no == block.task_no)
            & (Video.block_no == block.block_no)
        )
        .order_by(Video.video_no.asc())
    ).all()
    for video in videos:
        chunks.extend(
            _split_into_chunks(
                task=task,
                block_no=block.block_no,
                content_type="video_caption",
                text=video.caption,
                source_ordinal=video.video_no,
                asset_uri=build_production_asset_url(task, video.filename),
            )
        )

    return chunks


def _split_into_chunks(
    *,
    task: Task,
    block_no: int,
    content_type: str,
    text: str | None,
    source_ordinal: int | str = 0,
    asset_uri: str | None = None,
) -> Iterable[RagChunk]:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return []

    parts: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(start + CHUNK_SIZE, len(cleaned))
        parts.append(cleaned[start:end])
        if end == len(cleaned):
            break
        start = max(end - CHUNK_OVERLAP, start + 1)

    return [
        RagChunk(
            chunk_id=_chunk_id(task.project_id, task.task_no, block_no, content_type, source_ordinal, index),
            project_id=task.project_id,
            task_no=task.task_no,
            project_name=task.project.name if task.project else "",
            task_name=task.name,
            category_id=task.category_id,
            content_type=content_type,
            text=part,
            source_uri=f"/tasks/{task.project_id}/{task.task_no}",
            asset_uri=asset_uri,
            updated_at=None,
        )
        for index, part in enumerate(parts)
    ]


def _chunk_id(
    project_id: str,
    task_no: int,
    block_no: int,
    content_type: str,
    source_ordinal: int | str,
    chunk_index: int,
) -> str:
    return f"{project_id}_{task_no}_{block_no}_{content_type}_{source_ordinal}_{chunk_index:04d}"


def _task_metadata_text(task: Task) -> str:
    project = task.project
    category = task.category
    values = [
        project.name if project else None,
        str(project.year) if project else None,
        project.client if project else None,
        project.collaborators if project else None,
        task.name,
        str(task.task_year),
        category.name if category else None,
    ]
    return " ".join(value for value in values if value)
