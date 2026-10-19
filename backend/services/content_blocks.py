"""
Content block serialization helpers.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from flask import current_app
from sqlalchemy import select

from backend.extensions import db
from backend.models import Block, Task
from backend.repositories import generate_path, select_image_by_block, select_text_by_block, select_video_by_block


def serialize_task_content(task: Task) -> list[dict[str, Any]]:
    """Build the frontend-facing content block payload for a task."""

    blocks = db.session.scalars(
        select(Block)
        .where(
            (Block.project_id == task.project_id) &
            (Block.task_no == task.task_no)
        )
        .order_by(Block.block_no.asc())
    ).all()

    return [serialize_block_content(task, block) for block in blocks]


def serialize_block_content(task: Task, block: Block) -> dict[str, Any]:
    """Serialize one block into the shared API/preview shape."""

    text_rows = list(select_text_by_block(block))
    images = select_image_by_block(block)
    videos = select_video_by_block(block)

    image_entries = [
        {
            "src": build_production_asset_url(task, image.filename),
            "caption": image.caption,
            "sourceAnchor": f"rag-block-{block.block_no}-image_caption-{image.image_no}",
        }
        for image in images
    ]
    video_entries = [
        {
            "src": build_production_asset_url(task, video.filename),
            "caption": video.caption,
            "sourceAnchor": f"rag-block-{block.block_no}-video_caption-{video.video_no}",
        }
        for video in videos
    ]

    return {
        "blockNo": block.block_no,
        "type": block.block_type,
        "images": [entry["src"] for entry in image_entries],
        "captions": [entry["caption"] for entry in image_entries],
        "imagesWithCaptions": image_entries,
        "texts": [text.content for text in text_rows],
        "textAnchors": [f"rag-block-{block.block_no}-text-{text.text_no}" for text in text_rows],
        "videosWithCaptions": video_entries,
    }


def serialize_task_thumbnail(task: Task) -> dict[str, Any]:
    gif = (generate_path(task) / "thumbnail.gif").exists()
    return {
        "thumbnailUrl": build_production_asset_url(task, "thumbnail.gif" if gif else "thumbnail.webp"),
        "thumbnailPosterUrl": build_production_asset_url(task, "thumbnail.png") if gif else None,
        "thumbnailVideoUrl": build_production_asset_url(task, "thumbnail.mp4")
        if (generate_path(task) / "thumbnail.mp4").exists() else None,
    }


def build_production_asset_url(task: Task, filename: str) -> str:
    """Build the public URL for one stored production asset."""

    upload_root = Path(current_app.config["ASSET_ROOT"])
    task_folder = generate_path(task)
    rel_folder = task_folder.relative_to(upload_root).as_posix()
    asset_url = f"/assets/{rel_folder}/{filename}"
    asset_path = task_folder / filename
    if not asset_path.exists():
        return asset_url

    return f"{asset_url}?v={asset_path.stat().st_mtime_ns}"
