"""Add column_summaries to papers for editable per-column notes.

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "column_summaries" not in {column["name"] for column in inspector.get_columns("papers")}:
        op.add_column("papers", sa.Column("column_summaries", sa.JSON(), nullable=True))
    op.execute(sa.text("UPDATE papers SET column_summaries = CAST('{}' AS JSON) WHERE column_summaries IS NULL"))
    op.alter_column("papers", "column_summaries", existing_type=sa.JSON(), nullable=False)


def downgrade() -> None:
    op.drop_column("papers", "column_summaries")
