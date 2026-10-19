"""
Database models definition. Defines the schema.
"""

from datetime import datetime, timezone

from sqlalchemy.orm import Mapped
from sqlalchemy.orm import mapped_column, relationship
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy import Boolean, DateTime, ForeignKey, ForeignKeyConstraint, JSON, PrimaryKeyConstraint, false

# ORM DB classes definition
from backend.extensions import db


# model creation
class Category(db.Model):
    """Table category"""

    __tablename__ = "category"

    # table keys
    # TODO category_id is the only 1-based id right now
    category_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(nullable=False, unique=True)

    # set relationships so Python can pick up the nested objects
    tasks: Mapped[list["Task"]] = relationship(back_populates="category")


# model creation
class Visibility(db.Model):
    """Table visibility"""

    __tablename__ = "visibility"

    # table keys
    # TODO category_id is the only 1-based id right now
    visibility_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(nullable=False, unique=True) # public, internal, hidden

    # set relationships so Python can pick up the nested objects
    tasks: Mapped[list["Task"]] = relationship(back_populates="visibility")


class Task(db.Model):
    """Table task"""

    __tablename__ = "task"

    # table/foreign keys
    project_id: Mapped[str] = mapped_column(ForeignKey("project.project_id"), nullable=False)
    category_id: Mapped[int] = mapped_column(ForeignKey("category.category_id"), nullable=False)
    visibility_id: Mapped[int] = mapped_column(ForeignKey("visibility.visibility_id"), nullable=False) 
    task_no: Mapped[int] = mapped_column(nullable=False)
    task_year: Mapped[int] = mapped_column(nullable=False) 
    name: Mapped[str] = mapped_column(nullable=False)
    link: Mapped[str] = mapped_column(nullable=True)
    enable_rag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[str | None] = mapped_column(nullable=True)

    # optional fields -> will default to equivalent project fields if not provided
    # TODO implementation
    # year: Mapped[int] = mapped_column(nullable=True)
    # client: Mapped[str] = mapped_column(nullable=True)
    # collaborators: Mapped[str] = mapped_column(nullable=True)

    __table_args__ = (
        PrimaryKeyConstraint("project_id", "task_no"),
    )
    
    # set relationships so Python can pick up the nested objects
    project: Mapped["Project"] = relationship(back_populates="tasks") # point to tasks field on Project class
    visibility: Mapped["Visibility"] = relationship(back_populates="tasks") # point to tasks field on Visibility class
    category: Mapped["Category"] = relationship(back_populates="tasks") # point to tasks field on Category class
    user_tasks: Mapped[list["UserTask"]] = relationship(back_populates="task", passive_deletes=True)
    blocks: Mapped[list["Block"]] = relationship(back_populates="task", cascade="all, delete-orphan", passive_deletes=True)
    rag_refresh_marker: Mapped["RagRefreshMarker"] = relationship(
        back_populates="task",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
    )

    @hybrid_property
    def task_id(self) -> str:
        return f"{self.project_id}-{self.task_no}"
    
    
class RagRefreshMarker(db.Model):
    """Production Task content waiting to be refreshed into the RAG index."""

    __tablename__ = "rag_refresh_marker"

    project_id: Mapped[str] = mapped_column(nullable=False)
    task_no: Mapped[int] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(nullable=False, default="needed")
    marked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        PrimaryKeyConstraint("project_id", "task_no"),
        ForeignKeyConstraint(
            ["project_id", "task_no"],
            ["task.project_id", "task.task_no"],
            ondelete="CASCADE",
        ),
    )

    task: Mapped["Task"] = relationship(back_populates="rag_refresh_marker")


class Project(db.Model):
    """Table project"""

    # table keys
    __tablename__ = "project"

    # foreign keys
    project_id: Mapped[str] = mapped_column(primary_key=True) # project id can have letters (i.e. P15777) - thus the str type
    confidential: Mapped[bool] = mapped_column(nullable=False, default=False)
    name: Mapped[str] = mapped_column(nullable=False)
    year: Mapped[int] = mapped_column(nullable=False)
    client: Mapped[str] = mapped_column(nullable=True)
    collaborators: Mapped[str] = mapped_column(nullable=True)

    # set relationships so Python can pick up the nested objects
    tasks: Mapped[list["Task"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class User(db.Model):
    """Table user"""
    
    __tablename__ = "user"

    # table keys
    user_id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(nullable=False)
    surname: Mapped[str] = mapped_column(nullable=False)
    portrait: Mapped[str] = mapped_column(nullable=False)
    active: Mapped[bool] = mapped_column(nullable=False, default=True)

    # set relationships so Python can pick up the nested objects
    user_tasks: Mapped[list["UserTask"]] = relationship(back_populates="user")


class UserTask(db.Model):
    """Table user task"""
    
    __tablename__ = "user_task"

    # foreign keys
    user_id: Mapped[int] = mapped_column(ForeignKey("user.user_id"), nullable=False)

    project_id: Mapped[str] = mapped_column(nullable=False)
    task_no: Mapped[int] = mapped_column(nullable=False)

    # set relationships so Python can pick up the nested objects
    user: Mapped["User"] = relationship(back_populates="user_tasks")
    task: Mapped["Task"] = relationship(back_populates="user_tasks")

    __table_args__ = (
    PrimaryKeyConstraint("user_id", "project_id", "task_no"),
    ForeignKeyConstraint(
        ["project_id", "task_no"],
        ["task.project_id", "task.task_no"],
        ondelete="CASCADE"
    )
    )


class Block(db.Model):
    """Table block (for content blocks)"""
    
    __tablename__ = "block"

    # composite keys to create a block ID
    project_id: Mapped[str] = mapped_column(nullable=False)
    task_no: Mapped[int] = mapped_column(nullable=False)
    block_no: Mapped[int] = mapped_column(nullable=False)

    # table keys
    block_type: Mapped[str] = mapped_column(nullable=False)

    __table_args__ = (
    PrimaryKeyConstraint("project_id", "task_no", "block_no"),
    ForeignKeyConstraint(
        ["project_id", "task_no"],
        ["task.project_id", "task.task_no"]
    )
    )

    # set relationships so Python can pick up the nested objects
    task: Mapped["Task"] = relationship(back_populates="blocks")
    texts: Mapped[list["Text"]] = relationship(back_populates="block", cascade="all, delete-orphan")
    images: Mapped[list["Image"]] = relationship(back_populates="block", cascade="all, delete-orphan")
    videos: Mapped[list["Video"]] = relationship(back_populates="block", cascade="all, delete-orphan")


class Text(db.Model):
    """Table text"""
    
    __tablename__ = "text"

    # composite keys to create a text ID
    project_id: Mapped[str] = mapped_column(nullable=False)
    task_no: Mapped[int] = mapped_column(nullable=False)
    block_no: Mapped[int] = mapped_column(nullable=False)
    text_no: Mapped[int] = mapped_column(nullable=False)

    # table keys
    content: Mapped[str] = mapped_column(nullable=False)

    __table_args__ = (
        PrimaryKeyConstraint("project_id", "task_no", "block_no", "text_no"),
        ForeignKeyConstraint(
            ["project_id", "task_no", "block_no"],
            ["block.project_id", "block.task_no", "block.block_no"]
        )
    )
    
    # set relationships so Python can pick up the nested objects
    block: Mapped["Block"] = relationship(back_populates="texts")


class Image(db.Model):
    """Table image"""
    
    __tablename__ = "image"

    # composite keys to create an image ID
    project_id: Mapped[str] = mapped_column(nullable=False)
    task_no: Mapped[int] = mapped_column(nullable=False)
    block_no: Mapped[int] = mapped_column(nullable=False)
    image_no: Mapped[str] = mapped_column(nullable=False)

    # table keys
    filename: Mapped[str] = mapped_column(nullable=False)
    caption: Mapped[str] = mapped_column(nullable=False)

    __table_args__ = (
        PrimaryKeyConstraint("project_id", "task_no", "block_no", "image_no"),
        ForeignKeyConstraint(
            ["project_id", "task_no", "block_no"],
            ["block.project_id", "block.task_no", "block.block_no"]
        )
    )

    # set relationships so Python can pick up the nested objects
    block: Mapped["Block"] = relationship(back_populates="images")


class Video(db.Model):
    """Table video"""
    
    __tablename__ = "video"


    # composite keys to create a text ID
    project_id: Mapped[str] = mapped_column(nullable=False)
    task_no: Mapped[int] = mapped_column(nullable=False)
    block_no: Mapped[int] = mapped_column(nullable=False)
    video_no: Mapped[int] = mapped_column(nullable=False)

    # table keys
    filename: Mapped[str] = mapped_column(nullable=False)
    caption: Mapped[str] = mapped_column(nullable=False)

    __table_args__ = (
        PrimaryKeyConstraint("project_id", "task_no", "block_no", "video_no"),
        ForeignKeyConstraint(
            ["project_id", "task_no", "block_no"],
            ["block.project_id", "block.task_no", "block.block_no"]
        )
    )

    # set relationships so Python can pick up the nested objects
    block: Mapped["Block"] = relationship(back_populates="videos")


class Draft(db.Model):
    """Saved editorial work before publication."""

    __tablename__ = "draft"

    draft_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    status: Mapped[str] = mapped_column(nullable=False, default="active")
    intent: Mapped[str] = mapped_column(nullable=False)
    source_project_id: Mapped[str | None] = mapped_column(nullable=True)
    source_task_no: Mapped[int | None] = mapped_column(nullable=True)
    title: Mapped[str] = mapped_column(nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    published_project_id: Mapped[str | None] = mapped_column(nullable=True)
    published_task_no: Mapped[int | None] = mapped_column(nullable=True)
    media: Mapped[list["DraftMedia"]] = relationship(back_populates="draft", cascade="all, delete-orphan")

class DraftMedia(db.Model):
    """Media staged for a Draft before publication."""

    __tablename__ = "draft_media"

    draft_media_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey("draft.draft_id"), nullable=False)
    filename: Mapped[str] = mapped_column(nullable=False)
    original_filename: Mapped[str] = mapped_column(nullable=False)
    content_type: Mapped[str] = mapped_column(nullable=False)
    byte_size: Mapped[int] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    draft: Mapped["Draft"] = relationship(back_populates="media")
