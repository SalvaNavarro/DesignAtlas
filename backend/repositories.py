"""
Encapsulates database access.
"""

from typing import Any
from pathlib import Path
import subprocess
import tempfile
import os

# CRUD operations utilities
from flask import abort, current_app
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError

# image processing
from PIL import Image as Img

from backend.extensions import db
from backend.models import (
    Project, 
    Task,
    Category,
    Visibility,
    Block,
    Text,
    Image,
    Video,
    User,
    UserTask
)


# session helpers
def commit() -> None:
    """Commit the current database session."""
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise


def get_or_404(model, pk: int | tuple):
    """Fetch an object or raise a 404 error."""
    obj = db.session.get(model, pk)
    if obj is None:
        abort(404, f"{model.__name__} not found.")
    return obj


def reset_db() -> None:
    """Recreate the database tables."""
    db.drop_all()
    db.create_all()
    db.session.commit()


# generic retrieval (for read operations)
def get_model(model, model_id: Any) -> None:
    """Return a model instance or raise 404."""
    return get_or_404(model, model_id)


def list_models(model, sort_column: str | None=None):
    """List rows for a model, optionally sorted."""

    if sort_column:
        return db.session.scalars(select(model).order_by(getattr(model, sort_column))).all()

    return db.session.scalars(select(model)).all()


def update_model(model, pk, **fields) -> None: # pass arguments as keyword arguments name="my name", etc. (not possitional)
    """Update a model with the supplied field values."""
    obj = get_model(model, pk)
    for field, value in fields.items():
        if value is not None:
            setattr(obj, field, value)
    commit()


def delete_model(model, pk) -> None:
    """Delete a model instance."""
    obj = get_or_404(model, pk)
    db.session.delete(obj)
    commit()


# class-specific CRUD for extra validation / enforcement
def create_category(name: str, auto_commit: bool = True) -> Category:
    """Create a category row."""
    category = Category(name=name.strip())
    db.session.add(category)
    if auto_commit:
        commit()
    else:
        db.session.flush()
    return category


def create_visibility(name: str, auto_commit: bool = True) -> Visibility:
    """Create a visibility row."""
    visibility = Visibility(name=name.strip())
    db.session.add(visibility)
    if auto_commit:
        commit()
    else:
        db.session.flush()
    return visibility


def create_task(project_id: int, visibility_id: int, category_id: int, 
                task_year: int, name: str, link: str | None = None,
                enable_rag: bool = False, auto_commit: bool = True) -> Task:
    """Create a task for a project."""

    task_no = next_task_no(project_id)
    task = Task(
        task_no=task_no,
        task_year=task_year,
        name=name.strip(),
        project_id=project_id,
        visibility_id=visibility_id,
        category_id=category_id,
        link=link,
        enable_rag=bool(enable_rag)
    )
    db.session.add(task)
    if auto_commit:
        commit()
    else:
        db.session.flush()

    return task


def create_project(project_id: str, name: str, year: int, 
                   client: str | None=None, collaborators: str | None=None, 
                   confidential: bool=False, auto_commit: bool = True) -> Project:
    """Create a project record."""
    
    project = Project(
        project_id=project_id,
        name=name.strip(),
        year=int(year),
        client=client.strip() if client is not None else None,
        collaborators=collaborators.strip() if collaborators is not None else None,
        confidential=bool(confidential)
    )
    db.session.add(project)
    if auto_commit:
        commit()
    else:
        db.session.flush()
    return project


def create_user(name: str, surname: str, portrait: str, auto_commit: bool = True) -> User:
    """Create a user record."""
    user = User(
        name=name,
        surname=surname,
        portrait=portrait
    )
    db.session.add(user)
    if auto_commit:
        commit()
    else:
        db.session.flush()
    return user


def create_user_task(user: User, task: Task, auto_commit: bool = True) -> UserTask:
    """Link a user to a task."""
    link = UserTask(user=user, task=task)
    db.session.add(link)
    if auto_commit:
        commit()
    else:
        db.session.flush()
    return link


def create_thumbnail(img_file: Any, task: Task) -> None:
    """Save optimized thumbnail media and a backwards-compatible poster."""
    from backend.services.thumbnails import install_thumbnail
    install_thumbnail(img_file, generate_path(task))


def create_block(task: Task, block_no: int, block_type: str, auto_commit: bool = True) -> Block:
    """Create a content block."""
    block = Block(block_no=block_no, block_type=block_type, task=task)
    db.session.add(block)
    if auto_commit:
        commit()
    else:
        db.session.flush()
    return block


def create_text(block: Block, text_no: int, content: str, auto_commit: bool = True) -> Text:
    """Create a text block entry."""
    text = Text(
        project_id=block.project_id,
        task_no=block.task_no,
        block_no=block.block_no,
        content=content, 
        text_no=text_no, 
        block=block)
    db.session.add(text)
    if auto_commit:
        commit()
    else:
        db.session.flush()
    return text


def create_image(
    block: Block,
    image_no: int | str,
    filename: str,
    caption: str,
    auto_commit: bool = True,
) -> Image:
    """Create an image block entry."""
    image = Image(
        project_id=block.project_id,
        task_no=block.task_no,
        block_no=block.block_no,
        filename=filename,
        image_no=str(image_no),
        caption=caption, 
        block=block)
    db.session.add(image)
    if auto_commit:
        commit()
    else:
        db.session.flush()
    return image


def create_video(
    block: Block,
    video_no: int,
    filename: str,
    caption: str,
    auto_commit: bool = True,
) -> Video:
    """Create a video block entry."""
    video = Video(
        project_id=block.project_id,
        task_no=block.task_no,
        block_no=block.block_no,
        filename=filename, 
        video_no=video_no,
        caption=caption, 
        block=block)
    db.session.add(video)
    if auto_commit:
        commit()
    else:
        db.session.flush()
    return video


# selection helpers
def select_text_by_block(block: Block) -> list[Text]:
    """Return text entries for a block."""

    stmt = select(Text).where(
        (Text.project_id == block.project_id) &
        (Text.task_no == block.task_no) &
        (Text.block_no == block.block_no)
    )
    stmt = stmt.order_by(Text.text_no.asc())
    return db.session.scalars(stmt).all()


def select_image_by_block(block: Block) -> list[Image]:
    """Return image entries for a block."""

    stmt = select(Image).where(
        (Image.project_id == block.project_id) &
        (Image.task_no == block.task_no) &
        (Image.block_no == block.block_no)
    )
    stmt = stmt.order_by(Image.image_no.asc())
    return db.session.scalars(stmt).all()


def select_video_by_block(block: Block) -> list[Video]:
    """Return video entries for a block."""

    stmt = select(Video).where(
        (Video.project_id == block.project_id) &
        (Video.task_no == block.task_no) &
        (Video.block_no == block.block_no)
    )
    stmt = stmt.order_by(Video.video_no.asc())
    return db.session.scalars(stmt).all()


# utility
def next_task_no(project_id: str):
    """Return the next task number for a project."""
    max_no = db.session.scalar(
        select(func.max(Task.task_no))
        .where(Task.project_id == project_id)
    )
    return 0 if max_no is None else max_no + 1


# paths
def _get_parent_folder(mode: str) -> Path:
    """Return the asset root for a mode."""
    if mode == "preview":
        return Path(current_app.config["PREVIEW_ASSETS_ROOT"])

    return Path(current_app.config["ASSET_ROOT"])


def generate_path(item: Project | Task | Block, mode="production") -> Path:
    """Build the storage path for a project, task, or block."""
    parent_folder = _get_parent_folder(mode)

    if isinstance(item, Project):
        return _generate_path_from_project(parent_folder, item)
    elif isinstance(item, Task):
        return _generate_path_from_task(parent_folder, item)
    elif isinstance(item, Block):
        return _generate_path_from_block(parent_folder, item)
    else:
        raise ValueError("Invalid item type for path generation.")
    

def _generate_path_from_project(parent_folder: Path, project: Project) -> Path:
    """Build the path for a project."""
    return parent_folder / Path(f"{project.project_id}_{project.name.replace(' ', '_')}")


def _generate_path_from_task(parent_folder: Path, task: Task) -> Path:
    """Build the path for a task."""
    project_folder = _generate_path_from_project(parent_folder, get_model(Project, task.project_id))
    project_folder.mkdir(parents=True, exist_ok=True)
    return project_folder / f"{str(task.task_no).zfill(3)}_{task.name.replace(' ', '_')}"


def _generate_path_from_block(parent_folder: Path, block) -> Path:
    """Build the path for a block."""
    task = get_model(Task, (block.project_id, block.task_no))
    return _generate_path_from_task(parent_folder, task)

# media preparation
def save_image_file(
    path_source: Project | Task | Block,
    image_file: Any,
    filename: str,
    mode: str = "production",
) -> Path:
    """Save an uploaded image to disk."""
    try:
        folder = generate_path(path_source, mode)
        folder.mkdir(parents=True, exist_ok=True)
        img = Img.open(image_file)
        img = img.convert("RGB")
        dest = folder / filename
        img.save(dest, "WEBP")
        return dest
    except Exception as e:
        raise RuntimeError(f"Error saving image {filename}: {e}") from e


def save_video_file(
    path_source: Project | Task | Block,
    video_file: Any,
    filename: str,
    mode: str = "production",
) -> Path:
    """Transcode an uploaded video to MP4."""
    """
    Save an uploaded video and convert it to a web-friendly MP4 (H.264 + AAC),
    using robust ffmpeg settings:
      - scales to max 1280px wide (keeps aspect ratio)
      - yuv420p for broad compatibility
      - +faststart for progressive playback
    """

    tmp_path = None
    try:
        folder: Path = generate_path(path_source, mode)
        folder.mkdir(parents=True, exist_ok=True)

        # Always output mp4 for maximum browser compatibility
        dest = folder / f"{Path(filename).stem}.mp4"

        # 1) Save upload to a temp file (avoid .stream.read() memory issues)
        fd, tmp_path = tempfile.mkstemp(
            suffix=Path(getattr(video_file, "filename", "")).suffix or ".upload"
        )
        os.close(fd)

        # Flask/Werkzeug FileStorage: this is the most reliable way
        video_file.save(tmp_path)

        # sanity check
        if os.path.getsize(tmp_path) == 0:
            raise RuntimeError(f"Temp upload is empty: {tmp_path}")

        # 2) Transcode to MP4 (H.264/AAC) + faststart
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
        raise RuntimeError(f"Error saving video {filename}: {e}") from e

    finally:
        # cleanup temp file
        if tmp_path:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
