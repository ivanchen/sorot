"""Add golden_items, eval_runs, and eval_results tables for Feature 1."""

from alembic import op
import sqlalchemy as sa

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "golden_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dataset", sa.String(64), nullable=False, server_default="claims_v1"),
        sa.Column("source_claim_id", sa.Integer(), nullable=True),
        sa.Column("paper_title", sa.String(512), nullable=False, server_default=""),
        sa.Column("column_name", sa.String(32), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("claim_text", sa.Text(), nullable=False),
        sa.Column("claim_quote", sa.Text(), nullable=True),
        sa.Column("paragraphs", sa.JSON(), nullable=False),
        sa.Column("human_verdict", sa.String(16), nullable=False),
        sa.Column("split", sa.String(8), nullable=False, server_default="test"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_golden_user_dataset", "golden_items", ["user_id", "dataset"])

    op.create_table(
        "eval_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dataset", sa.String(64), nullable=False),
        sa.Column("split", sa.String(8), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("model", sa.String(64), nullable=False),
        sa.Column("judge_prompt_hash", sa.String(64), nullable=True),
        sa.Column("prompt_version", sa.String(32), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("baseline_run_id", sa.Integer(), nullable=True),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("regression", sa.String(16), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_eval_runs_user_id", "eval_runs", ["user_id"])

    op.create_table(
        "eval_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("eval_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "golden_item_id",
            sa.Integer(),
            sa.ForeignKey("golden_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("judge_label", sa.String(24), nullable=True),
        sa.Column("judge_reason", sa.Text(), nullable=True),
        sa.Column("judge_confidence", sa.String(16), nullable=True),
        sa.Column("expected_label", sa.String(24), nullable=False),
        sa.Column("agrees", sa.Boolean(), nullable=True),
        sa.Column("quote_status", sa.String(16), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
    )
    op.create_index("ix_eval_results_run_id", "eval_results", ["run_id"])


def downgrade() -> None:
    op.drop_table("eval_results")
    op.drop_table("eval_runs")
    op.drop_table("golden_items")
