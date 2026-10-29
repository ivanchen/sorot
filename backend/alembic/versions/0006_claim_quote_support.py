"""Add claim.quote_support for quote-supports-claim labels.

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = {column["name"] for column in inspector.get_columns("claims")}
    if "quote_support" not in existing:
        op.add_column("claims", sa.Column("quote_support", sa.String(length=16), nullable=True))
    op.execute(sa.text("UPDATE claims SET quote_support = 'unchecked' WHERE quote_support IS NULL"))
    op.alter_column("claims", "quote_support", existing_type=sa.String(length=16), nullable=False)


def downgrade() -> None:
    op.drop_column("claims", "quote_support")
