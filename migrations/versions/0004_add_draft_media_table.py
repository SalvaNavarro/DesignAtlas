"""Add draft media table.

Revision ID: 0004_add_draft_media_table
Revises: 0003_add_draft_table
Create Date: 2026-09-16
"""
from alembic import op
import sqlalchemy as sa


revision = "0004_add_draft_media_table"
down_revision = "0003_add_draft_table"
branch_labels = None
depends_on = None


def _has_table(table_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return table_name in inspector.get_table_names()


def upgrade():
    if _has_table("draft_media"):
        return

    op.create_table(
        "draft_media",
        sa.Column("draft_media_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("draft_id", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("original_filename", sa.String(), nullable=False),
        sa.Column("content_type", sa.String(), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["draft_id"], ["draft.draft_id"]),
        sa.PrimaryKeyConstraint("draft_media_id"),
    )


def downgrade():
    if not _has_table("draft_media"):
        return

    op.drop_table("draft_media")