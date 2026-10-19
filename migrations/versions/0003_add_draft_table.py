"""Add loader draft table.

Revision ID: 0003_add_draft_table
Revises: 0002_add_user_active
Create Date: 2026-09-16
"""
from alembic import op
import sqlalchemy as sa


revision = "0003_add_draft_table"
down_revision = "0002_add_user_active"
branch_labels = None
depends_on = None


def _has_table(table_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return table_name in inspector.get_table_names()


def upgrade():
    if _has_table("draft"):
        return

    op.create_table(
        "draft",
        sa.Column("draft_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("intent", sa.String(), nullable=False),
        sa.Column("source_project_id", sa.String(), nullable=True),
        sa.Column("source_task_no", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_project_id", sa.String(), nullable=True),
        sa.Column("published_task_no", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("draft_id"),
    )


def downgrade():
    if not _has_table("draft"):
        return

    op.drop_table("draft")