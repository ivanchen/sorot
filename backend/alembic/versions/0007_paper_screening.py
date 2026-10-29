"""Add papers.screening JSON for venue and inclusion screening.

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    paper_cols = {c["name"] for c in inspector.get_columns("papers")}
    if "screening" not in paper_cols:
        # MySQL JSON columns cannot use DEFAULT in ALTER TABLE; backfill then enforce NOT NULL.
        op.add_column("papers", sa.Column("screening", sa.JSON(), nullable=True))
        op.execute(sa.text("UPDATE papers SET screening = CAST('{}' AS JSON) WHERE screening IS NULL"))
        op.alter_column("papers", "screening", existing_type=sa.JSON(), nullable=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    paper_cols = {c["name"] for c in inspector.get_columns("papers")}
    if "screening" in paper_cols:
        op.drop_column("papers", "screening")
