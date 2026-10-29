"""Add highlight_rects to claims for PDF overlay highlights.

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # MySQL JSON columns cannot use DEFAULT in ALTER TABLE; backfill then enforce NOT NULL.
    op.add_column("claims", sa.Column("highlight_rects", sa.JSON(), nullable=True))
    op.execute(sa.text("UPDATE claims SET highlight_rects = CAST('[]' AS JSON) WHERE highlight_rects IS NULL"))
    op.alter_column("claims", "highlight_rects", existing_type=sa.JSON(), nullable=False)


def downgrade() -> None:
    op.drop_column("claims", "highlight_rects")
