"""Shared helpers for the per-project multipart seed files."""
from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
from pathlib import Path
import mimetypes

_files = ContextVar("seed_files", default=None)


@contextmanager
def seed_files():
    """Close all seed media, including files opened by a failed module import."""
    with ExitStack() as stack:
        token = _files.set(stack)
        try:
            yield
        finally:
            _files.reset(token)


def get_image_file_tuple(filename: str, base_dir: Path):
    file = (base_dir / filename).open("rb")
    stack = _files.get()
    if stack is not None:
        stack.enter_context(file)
    return file, filename, mimetypes.guess_type(filename)[0] or "application/octet-stream"


get_video_file_tuple = get_image_file_tuple
get_gif_file_tuple = get_image_file_tuple


def get_seed_user_id():
    from backend.models import User
    users = User.query.all()
    if len(users) != 1:
        raise ValueError("Design Atlas requires exactly one team member in backend/team.json.")
    return users[0].user_id


def get_seed_category_id(name):
    from backend.models import Category
    return Category.query.filter_by(name=name).one().category_id
