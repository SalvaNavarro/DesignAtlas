"""Add RAG refresh marker table.

Revision ID: 0005_add_rag_refresh_marker_table
Revises: 0004_add_draft_media_table
Create Date: 2026-09-17
"""
from alembic import op
import sqlalchemy as sa


revision = "0005_add_rag_refresh_marker_table"
down_revision = "0004_add_draft_media_table"
branch_labels = None
depends_on = None


def _has_table(table_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return table_name in inspector.get_table_names()


def upgrade():
    if _has_table("rag_refresh_marker"):
        return

    op.create_table(
        "rag_refresh_marker",
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("task_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("marked_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "task_no"],
            ["task.project_id", "task.task_no"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("project_id", "task_no"),
    )


def downgrade():
    if not _has_table("rag_refresh_marker"):
        return

    op.drop_table("rag_refresh_marker")