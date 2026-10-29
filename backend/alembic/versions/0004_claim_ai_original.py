"""Store original AI note/quote when user corrects a claim.

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = {column["name"] for column in inspector.get_columns("claims")}
    if "original_ai_text" not in existing:
        op.add_column("claims", sa.Column("original_ai_text", sa.Text(), nullable=True))
    if "original_ai_quote" not in existing:
        op.add_column("claims", sa.Column("original_ai_quote", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("claims", "original_ai_quote")
    op.drop_column("claims", "original_ai_text")
