"""Initial DesignAtlas schema before tracked user.active migration.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-09-11
"""
from alembic import op
import sqlalchemy as sa


revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "category",
        sa.Column("category_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("category_id"),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "project",
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("confidential", sa.Boolean(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("client", sa.String(), nullable=True),
        sa.Column("collaborators", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("project_id"),
    )
    op.create_table(
        "user",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("surname", sa.String(), nullable=False),
        sa.Column("portrait", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "visibility",
        sa.Column("visibility_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("visibility_id"),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "task",
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("visibility_id", sa.Integer(), nullable=False),
        sa.Column("task_no", sa.Integer(), nullable=False),
        sa.Column("task_year", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("link", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["category_id"], ["category.category_id"]),
        sa.ForeignKeyConstraint(["project_id"], ["project.project_id"]),
        sa.ForeignKeyConstraint(["visibility_id"], ["visibility.visibility_id"]),
        sa.PrimaryKeyConstraint("project_id", "task_no"),
    )
    op.create_table(
        "block",
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("task_no", sa.Integer(), nullable=False),
        sa.Column("block_no", sa.Integer(), nullable=False),
        sa.Column("block_type", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["project_id", "task_no"], ["task.project_id", "task.task_no"]),
        sa.PrimaryKeyConstraint("project_id", "task_no", "block_no"),
    )
    op.create_table(
        "user_task",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("task_no", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["project_id", "task_no"], ["task.project_id", "task.task_no"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["user.user_id"]),
        sa.PrimaryKeyConstraint("user_id", "project_id", "task_no"),
    )
    op.create_table(
        "image",
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("task_no", sa.Integer(), nullable=False),
        sa.Column("block_no", sa.Integer(), nullable=False),
        sa.Column("image_no", sa.String(), nullable=False),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("caption", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["project_id", "task_no", "block_no"], ["block.project_id", "block.task_no", "block.block_no"]),
        sa.PrimaryKeyConstraint("project_id", "task_no", "block_no", "image_no"),
    )
    op.create_table(
        "text",
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("task_no", sa.Integer(), nullable=False),
        sa.Column("block_no", sa.Integer(), nullable=False),
        sa.Column("text_no", sa.Integer(), nullable=False),
        sa.Column("content", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["project_id", "task_no", "block_no"], ["block.project_id", "block.task_no", "block.block_no"]),
        sa.PrimaryKeyConstraint("project_id", "task_no", "block_no", "text_no"),
    )
    op.create_table(
        "video",
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("task_no", sa.Integer(), nullable=False),
        sa.Column("block_no", sa.Integer(), nullable=False),
        sa.Column("video_no", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("caption", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["project_id", "task_no", "block_no"], ["block.project_id", "block.task_no", "block.block_no"]),
        sa.PrimaryKeyConstraint("project_id", "task_no", "block_no", "video_no"),
    )


def downgrade():
    op.drop_table("video")
    op.drop_table("text")
    op.drop_table("image")
    op.drop_table("user_task")
    op.drop_table("block")
    op.drop_table("task")
    op.drop_table("visibility")
    op.drop_table("user")
    op.drop_table("project")
    op.drop_table("category")
