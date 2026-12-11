"""Add MCP checks, view tickets, audit log, and trace columns (Feature 3 Phases 3-5)."""

from alembic import op
import sqlalchemy as sa

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mcp_checks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "view_tickets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_hash", sa.String(64), unique=True, nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("paper_id", sa.Integer(), sa.ForeignKey("papers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "mcp_audit_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("tool_name", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "rate_limit_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.add_column("papers", sa.Column("sha256", sa.String(64), nullable=True))
    op.add_column("llm_traces", sa.Column("source", sa.String(32), nullable=True))
    op.add_column("llm_traces", sa.Column("oauth_client_id", sa.String(128), nullable=True))
    op.add_column("llm_traces", sa.Column("mcp_tool", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("llm_traces", "mcp_tool")
    op.drop_column("llm_traces", "oauth_client_id")
    op.drop_column("llm_traces", "source")
    op.drop_column("papers", "sha256")
    op.drop_table("rate_limit_events")
    op.drop_table("mcp_audit_log")
    op.drop_table("view_tickets")
    op.drop_table("mcp_checks")
