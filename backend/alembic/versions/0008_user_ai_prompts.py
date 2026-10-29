"""Add users.ai_prompts JSON for customizable DeepSeek system prompts.

Revision ID: 0008
Revises: 0007
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    user_cols = {c["name"] for c in inspector.get_columns("users")}
    if "ai_prompts" not in user_cols:
        op.add_column("users", sa.Column("ai_prompts", sa.JSON(), nullable=True))
        op.execute(sa.text("UPDATE users SET ai_prompts = CAST('{}' AS JSON) WHERE ai_prompts IS NULL"))
        op.alter_column("users", "ai_prompts", existing_type=sa.JSON(), nullable=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    user_cols = {c["name"] for c in inspector.get_columns("users")}
    if "ai_prompts" in user_cols:
        op.drop_column("users", "ai_prompts")
