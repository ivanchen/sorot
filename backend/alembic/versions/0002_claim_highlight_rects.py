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
    # MySQL/MariaDB JSON columns often cannot use DEFAULT in ALTER TABLE;
    # backfill then enforce NOT NULL. Use a JSON literal string — CAST(... AS JSON)
    # is not valid on older MariaDB.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("claims")}
    if "highlight_rects" not in cols:
        op.add_column("claims", sa.Column("highlight_rects", sa.JSON(), nullable=True))
    op.execute(sa.text("UPDATE claims SET highlight_rects = '[]' WHERE highlight_rects IS NULL"))
    op.alter_column("claims", "highlight_rects", existing_type=sa.JSON(), nullable=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("claims")}
    if "highlight_rects" in cols:
        op.drop_column("claims", "highlight_rects")
