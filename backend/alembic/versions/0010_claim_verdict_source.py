"""Add claim.verdict_source to distinguish human vs bulk-accepted verdicts.

Revision ID: 0010
Revises: 0009
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = {column["name"] for column in inspector.get_columns("claims")}
    if "verdict_source" not in existing:
        op.add_column("claims", sa.Column("verdict_source", sa.String(length=16), nullable=True))
    # Existing verdicts were set one-at-a-time in the audit UI.
    op.execute(
        sa.text(
            "UPDATE claims SET verdict_source = 'human' "
            "WHERE verdict IS NOT NULL AND verdict_source IS NULL"
        )
    )


def downgrade() -> None:
    op.drop_column("claims", "verdict_source")
