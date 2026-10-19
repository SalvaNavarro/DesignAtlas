"""
Processes media files and performs conversions.
"""

from __future__ import annotations

# Use postponed evaluation so type hints can reference types without requiring
# them to be fully imported or resolved immediately at module load time.

from pathlib import Path
from typing import BinaryIO

from PIL import Image
from backend.services.gifs import save_looping_gif


class ImageConverter:
    """Convert images to WebP for bulk imports or uploaded media."""

    def __init__(
        self,
        input_path: str | Path | None = None,
        output_path: str | Path | None = None,
        prefix: str = "image",
        start_index: int = 1,
        padding: int = 3,
        max_size: int = 1500,
    ) -> None:
        self.input_path = Path(input_path) if input_path is not None else None
        self.output_path = Path(output_path) if output_path is not None else None
        self.prefix = prefix
        self.start_index = start_index
        self.padding = padding
        self.max_size = max_size
        self.extensions = {
            ".jpg",
            ".jpeg",
            ".png",
            ".gif",
            ".bmp",
            ".tiff",
            ".webp",
            ".jfif",
        }

    def convert_and_rename(self, dry_run: bool = False) -> None:
        """Convert all supported images under input_path into WebP files."""

        if self.input_path is None or self.output_path is None:
            raise ValueError("input_path and output_path are required for bulk conversion.")

        files = sorted(
            p for p in self.input_path.rglob("*")
            if p.suffix.lower() in self.extensions
        )

        for folder in sorted({p.parent for p in files}):
            rel_folder = folder.relative_to(self.input_path)
            target_folder = self.output_path / rel_folder

            if target_folder.exists():
                for item in target_folder.iterdir():
                    if item.is_file():
                        item.unlink()

            if not dry_run:
                target_folder.mkdir(parents=True, exist_ok=True)

            folder_files = sorted(p for p in files if p.parent == folder)
            hero = [p for p in folder_files if p.stem.lower() == "hero"]
            others = [p for p in folder_files if p.stem.lower() != "hero"]

            for src_path in hero + others:
                dest_path = target_folder / f"{src_path.stem}.webp"
                if dry_run:
                    print(f"[DRY RUN] {src_path} -> {dest_path}")
                else:
                    self.convert_path_to_webp(src_path, dest_path)
                    print(f"Converted: {src_path} -> {dest_path}")

    def convert_upload_to_webp(self, upload: BinaryIO, dest_path: str | Path) -> Path:
        """Convert an upload to WebP, preserving GIF uploads as looping GIFs."""

        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)

        if hasattr(upload, "stream"):
            upload.stream.seek(0)
            source = upload.stream
        else:
            if hasattr(upload, "seek"):
                upload.seek(0)
            source = upload

        with Image.open(source) as img:
            if img.format == "GIF":
                return save_looping_gif(source, dest.with_suffix(".gif"))
            processed = self._normalize_image(img)
            processed.save(dest, "WEBP")

        return dest

    def convert_path_to_webp(self, src_path: str | Path, dest_path: str | Path) -> Path:
        """Convert one image path into a WebP file."""

        src = Path(src_path)
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)

        with Image.open(src) as img:
            processed = self._normalize_image(img)
            processed.save(dest, "WEBP")

        return dest

    def _normalize_image(self, img: Image.Image) -> Image.Image:
        """Resize oversized images and convert them to RGB for WebP output."""

        normalized = img.convert("RGB")
        width, height = normalized.size
        if width > self.max_size or height > self.max_size:
            ratio = self.max_size / max(width, height)
            resampling_filter = getattr(getattr(Image, "Resampling", None), "LANCZOS", None)
            if resampling_filter is None:
                resampling_filter = getattr(Image, "LANCZOS", None)
            if resampling_filter is not None:
                normalized = normalized.resize(
                    (int(width * ratio), int(height * ratio)),
                    resampling_filter,
                )
        return normalized


def image_upload_extension(upload) -> str:
    """Choose the persisted extension from decoded format, not the upload name."""
    source = getattr(upload, "stream", upload)
    position = source.tell()
    try:
        source.seek(0)
        with Image.open(source) as image:
            return "gif" if image.format == "GIF" else "webp"
    finally:
        source.seek(position)
