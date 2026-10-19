"""Add task enable_rag flag.

Revision ID: 0007_add_task_enable_rag
Revises: 0006_add_task_soft_delete_fields
Create Date: 2026-09-22
"""
from alembic import op
import sqlalchemy as sa


revision = "0007_add_task_enable_rag"
down_revision = "0006_add_task_soft_delete_fields"
branch_labels = None
depends_on = None


def _has_column(table_name: str, column_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return any(column["name"] == column_name for column in inspector.get_columns(table_name))


def upgrade():
    with op.batch_alter_table("task") as batch_op:
        if not _has_column("task", "enable_rag"):
            batch_op.add_column(sa.Column("enable_rag", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    with op.batch_alter_table("task") as batch_op:
        if _has_column("task", "enable_rag"):
            batch_op.drop_column("enable_rag")
