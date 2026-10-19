"""
Preview folder creation and preview media helpers.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

from flask import current_app

from backend.services.media import ImageConverter


def create_preview_id() -> str:
    """Return a unique identifier for one preview payload."""

    return uuid4().hex


def get_preview_folder(preview_id: str) -> Path:
    """Resolve and create the preview folder for a preview id."""

    folder = Path(current_app.config["PREVIEW_ASSETS_ROOT"]) / preview_id
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def save_preview_image(
    image_file,
    preview_id: str,
    filename: str,
    converter: ImageConverter | None = None,
) -> Path:
    """Normalize and save one preview image as WebP."""

    folder = get_preview_folder(preview_id)
    dest = folder / filename
    try:
        if converter is not None:
            return converter.convert_upload_to_webp(image_file, dest)

        return ImageConverter().convert_upload_to_webp(image_file, dest)
    except Exception as e:
        raise RuntimeError(f"Error saving preview image {filename}: {e}") from e


def save_preview_video(video_file, preview_id: str, filename: str) -> Path:
    """Normalize and save one preview video as MP4."""

    folder = get_preview_folder(preview_id)
    dest = folder / filename
    tmp_path = None

    try:
        fd, tmp_path = tempfile.mkstemp(
            suffix=Path(getattr(video_file, "filename", "")).suffix or ".upload"
        )
        os.close(fd)
        video_file.save(tmp_path)

        if os.path.getsize(tmp_path) == 0:
            raise RuntimeError(f"Temp upload is empty: {tmp_path}")

        result = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i", tmp_path,
                "-vf", "scale='min(1280,iw)':-2",
                "-c:v", "libx264",
                "-profile:v", "high",
                "-level", "4.1",
                "-pix_fmt", "yuv420p",
                "-crf", "23",
                "-preset", "veryfast",
                "-c:a", "aac",
                "-b:a", "128k",
                "-ac", "2",
                "-movflags", "+faststart",
                dest.as_posix(),
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        if result.returncode != 0:
            raise RuntimeError(
                "ffmpeg failed:\n"
                f"cmd: {result.args}\n"
                f"stderr: {result.stderr[-2000:]}"
            )

        if not dest.exists() or dest.stat().st_size == 0:
            raise RuntimeError(f"Output missing/empty: {dest}")

        return dest
    except Exception as e:
        raise RuntimeError(f"Error saving preview video {filename}: {e}") from e
    finally:
        if tmp_path:
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def build_preview_asset_url(preview_id: str, filename: str) -> str:
    """Build the public URL for one preview asset."""

    return f"/preview-assets/{preview_id}/{filename}"
