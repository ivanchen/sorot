"""Add papers.security_flags and claims.output_flags for Feature 2."""

from alembic import op
import sqlalchemy as sa

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("papers", sa.Column("security_flags", sa.JSON(), nullable=True))
    op.add_column("claims", sa.Column("output_flags", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("claims", "output_flags")
    op.drop_column("papers", "security_flags")
