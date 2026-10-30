"""Claim AI suggestions + paper rank fields for literature ordering.

Revision ID: 0012
Revises: 0011
Create Date: 2026-10-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    claim_cols = {c["name"] for c in inspector.get_columns("claims")}
    if "ai_suggestion" not in claim_cols:
        op.add_column("claims", sa.Column("ai_suggestion", sa.JSON(), nullable=True))

    paper_cols = {c["name"] for c in inspector.get_columns("papers")}
    if "review_rank" not in paper_cols:
        op.add_column("papers", sa.Column("review_rank", sa.Integer(), nullable=True))
    if "closeness_pct" not in paper_cols:
        op.add_column("papers", sa.Column("closeness_pct", sa.Integer(), nullable=True))
    if "closeness_rationale" not in paper_cols:
        op.add_column("papers", sa.Column("closeness_rationale", sa.Text(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    paper_cols = {c["name"] for c in inspector.get_columns("papers")}
    for col in ("closeness_rationale", "closeness_pct", "review_rank"):
        if col in paper_cols:
            op.drop_column("papers", col)
    claim_cols = {c["name"] for c in inspector.get_columns("claims")}
    if "ai_suggestion" in claim_cols:
        op.drop_column("claims", "ai_suggestion")
