"""Prepare card media once, keeping posters compatible with image-only consumers."""

from pathlib import Path
import os
import shutil
import subprocess
import tempfile
from typing import Any

from PIL import Image, ImageOps
from backend.services.gifs import save_looping_gif

VIDEO_SUFFIXES = {".mp4", ".mov", ".webm"}
MAX_VIDEO_BYTES = 100 * 1024 * 1024
THUMBNAIL_FILES = ("thumbnail.webp", "thumbnail.mp4", "thumbnail.gif", "thumbnail.png")


def is_video_thumbnail(storage: Any) -> bool:
    return Path(storage.filename or "").suffix.lower() in VIDEO_SUFFIXES


def prepare_thumbnail(storage: Any, folder: Path, stem: str = "thumbnail") -> Path:
    """Validate and encode an upload; callers supply isolated staging storage."""
    folder.mkdir(parents=True, exist_ok=True)
    poster = folder / f"{stem}.webp"
    if not is_video_thumbnail(storage):
        if (storage.mimetype or "").startswith("video/"):
            raise ValueError("Choose an MP4, MOV, or WebM video.")
        try:
            with Image.open(storage) as image:
                if image.format == "GIF":
                    image.convert("RGBA").save(folder / f"{stem}.png", "PNG")
                    return save_looping_gif(storage, folder / f"{stem}.gif")
                image = ImageOps.exif_transpose(image).convert("RGB")
                image.save(poster, "WEBP", quality=80)
        except Exception as exc:
            raise ValueError("The thumbnail could not be read. Choose an image, MP4, MOV, or WebM.") from exc
        return poster

    dest = folder / f"{stem}.mp4"
    try:
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / ("source" + Path(storage.filename).suffix.lower())
            total = 0
            with source.open("wb") as output:
                while chunk := storage.stream.read(1024 * 1024):
                    total += len(chunk)
                    if total > MAX_VIDEO_BYTES:
                        raise ValueError("Thumbnail videos must be 100 MB or smaller.")
                    output.write(chunk)
            # Crop to the displayed 4:3 frame, never upscale, cap rate without
            # adding frames to low-fps sources. VBV bounds bursts around 800 kb/s.
            _ffmpeg([
                "-f", "matroska" if source.suffix == ".webm" else "mov",
                "-i", str(source), "-map", "0:v:0", "-an", "-sn", "-dn",
                "-vf", "crop='min(iw,ih*4/3)':'min(ih,iw*3/4)',scale='trunc(min(640,iw)/2)*2':-2,setsar=1",
                "-fpsmax", "24", "-c:v", "libx264", "-preset", "fast",
                "-crf", "28", "-maxrate", "800k", "-bufsize", "1600k",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                "-map_metadata", "-1", "-threads", "2", str(dest),
            ], timeout=90)
            _ffmpeg(["-i", str(dest), "-frames:v", "1", str(poster)], timeout=10)
    except FileNotFoundError as exc:
        dest.unlink(missing_ok=True)
        poster.unlink(missing_ok=True)
        raise ValueError("Video optimization is unavailable. Configure FFmpeg on the application server and try again.") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        dest.unlink(missing_ok=True)
        poster.unlink(missing_ok=True)
        raise ValueError("Could not optimize this video. Try a shorter clip or another MP4, MOV, or WebM file.") from exc
    return dest


def _ffmpeg(arguments: list[str], *, timeout: int) -> None:
    subprocess.run(
        [os.environ.get("FFMPEG_BINARY", "ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *arguments],
        capture_output=True, check=True, timeout=timeout,
    )


def install_thumbnail(storage: Any, folder: Path) -> None:
    """Reuse trusted staged output, or prepare a direct upload before replacement."""
    folder.mkdir(parents=True, exist_ok=True)
    prepared = getattr(storage, "prepared_thumbnail_path", None)
    with tempfile.TemporaryDirectory(dir=folder) as temporary:
        source = Path(prepared) if prepared else prepare_thumbnail(storage, Path(temporary))
        files = {"thumbnail.webp": source.with_suffix(".webp")}
        if source.suffix == ".gif":
            files = {"thumbnail.gif": source, "thumbnail.png": source.with_suffix(".png")}
        elif source.suffix == ".mp4":
            files["thumbnail.mp4"] = source
        for filename in THUMBNAIL_FILES:
            if filename in files:
                shutil.copy2(files[filename], folder / filename)
            else:
                (folder / filename).unlink(missing_ok=True)
