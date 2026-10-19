"""Add soft delete fields to task.

Revision ID: 0006_add_task_soft_delete_fields
Revises: 0005_add_rag_refresh_marker_table
Create Date: 2026-09-18
"""
from alembic import op
import sqlalchemy as sa


revision = "0006_add_task_soft_delete_fields"
down_revision = "0005_add_rag_refresh_marker_table"
branch_labels = None
depends_on = None


def _has_column(table_name: str, column_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return any(column["name"] == column_name for column in inspector.get_columns(table_name))


def upgrade():
    with op.batch_alter_table("task") as batch_op:
        if not _has_column("task", "deleted_at"):
            batch_op.add_column(sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
        if not _has_column("task", "deleted_by"):
            batch_op.add_column(sa.Column("deleted_by", sa.String(), nullable=True))


def downgrade():
    with op.batch_alter_table("task") as batch_op:
        if _has_column("task", "deleted_by"):
            batch_op.drop_column("deleted_by")
        if _has_column("task", "deleted_at"):
            batch_op.drop_column("deleted_at")