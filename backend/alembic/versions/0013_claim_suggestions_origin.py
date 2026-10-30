"""Widen claim.origin for grokbot_suggestion; add project.settings JSON.

Revision ID: 0013
Revises: 0012
Create Date: 2026-10-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    op.alter_column(
        "claims",
        "origin",
        existing_type=sa.String(length=16),
        type_=sa.String(length=32),
        existing_nullable=False,
    )
    project_cols = {c["name"] for c in inspector.get_columns("projects")}
    if "settings" not in project_cols:
        op.add_column("projects", sa.Column("settings", sa.JSON(), nullable=True))
        op.execute(sa.text("UPDATE projects SET settings = '{}' WHERE settings IS NULL"))
        op.alter_column("projects", "settings", existing_type=sa.JSON(), nullable=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    project_cols = {c["name"] for c in inspector.get_columns("projects")}
    if "settings" in project_cols:
        op.drop_column("projects", "settings")
    op.alter_column(
        "claims",
        "origin",
        existing_type=sa.String(length=32),
        type_=sa.String(length=16),
        existing_nullable=False,
    )
