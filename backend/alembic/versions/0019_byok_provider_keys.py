"""Add user_provider_keys and llm_traces key attribution for Feature 6 (BYOK)."""

from alembic import op
import sqlalchemy as sa

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_provider_keys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("purpose", sa.String(16), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("base_url", sa.String(255), nullable=True),
        sa.Column("model", sa.String(128), nullable=True),
        sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("nonce", sa.LargeBinary(12), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last4", sa.String(8), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="untested"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_user_provider_keys_user_id", "user_provider_keys", ["user_id"])
    op.create_unique_constraint(
        "uq_user_provider_key", "user_provider_keys", ["user_id", "purpose", "provider"]
    )
    op.add_column("llm_traces", sa.Column("key_source", sa.String(16), nullable=True))
    op.add_column("llm_traces", sa.Column("key_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("llm_traces", "key_id")
    op.drop_column("llm_traces", "key_source")
    op.drop_table("user_provider_keys")
