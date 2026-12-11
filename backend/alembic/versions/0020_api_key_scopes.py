"""Add api_keys.scopes and api_keys.name for Feature 3 (MCP Phase 2)."""

from alembic import op
import sqlalchemy as sa

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("api_keys", sa.Column("scopes", sa.JSON(), nullable=True))
    op.add_column("api_keys", sa.Column("name", sa.String(128), nullable=True))


def downgrade() -> None:
    op.drop_column("api_keys", "name")
    op.drop_column("api_keys", "scopes")
