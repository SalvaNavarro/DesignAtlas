"""Add active flag to users.

Revision ID: 0002_add_user_active
Revises: 0001_initial_schema
Create Date: 2026-09-11
"""
from alembic import op
import sqlalchemy as sa


revision = "0002_add_user_active"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def _has_column(table_name: str, column_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return any(column["name"] == column_name for column in inspector.get_columns(table_name))


def upgrade():
    if _has_column("user", "active"):
        return

    with op.batch_alter_table("user") as batch_op:
        batch_op.add_column(
            sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true())
        )


def downgrade():
    if not _has_column("user", "active"):
        return

    with op.batch_alter_table("user") as batch_op:
        batch_op.drop_column("active")
