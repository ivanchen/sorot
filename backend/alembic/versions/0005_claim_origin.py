"""Add claim.origin for gap-review suggestions.

Revision ID: 0005
Revises: 0004
Create Date: 2026-10-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = {column["name"] for column in inspector.get_columns("claims")}
    if "origin" not in existing:
        op.add_column("claims", sa.Column("origin", sa.String(length=16), nullable=True))
    op.execute(sa.text("UPDATE claims SET origin = 'initial' WHERE origin IS NULL"))
    op.alter_column("claims", "origin", existing_type=sa.String(length=16), nullable=False)


def downgrade() -> None:
    op.drop_column("claims", "origin")
