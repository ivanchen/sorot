"""Store Grokbot reviews separately from final verdicts and record audit events.

Revision ID: 0014
Revises: 0013
Create Date: 2026-10-30
"""

from collections.abc import Sequence
from datetime import datetime, timezone
import re

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("claims", sa.Column("ai_review", sa.JSON(), nullable=True))
    op.add_column("api_keys", sa.Column("last_used_at", sa.DateTime(), nullable=True))
    bind = op.get_bind()
    claims = sa.table(
        "claims",
        sa.column("id", sa.Integer()),
        sa.column("text", sa.Text()),
        sa.column("verdict", sa.String()),
        sa.column("verdict_source", sa.String()),
        sa.column("ai_suggestion", sa.JSON()),
        sa.column("ai_review", sa.JSON()),
    )
    legacy = bind.execute(
        sa.select(claims.c.id, claims.c.text, claims.c.verdict, claims.c.ai_suggestion).where(
            claims.c.verdict_source == "grokbot"
        )
    )
    for claim_id, claim_text, old_verdict, old_suggestion in legacy:
        review = dict(old_suggestion) if isinstance(old_suggestion, dict) else {}
        mapped = {
            "correct": "correct",
            "partly_correct": "partly_correct",
            "incorrect": "incorrect",
            "not_found": "not_found",
            "wrong": "incorrect",
            "unsure": "not_found",
        }.get(old_verdict, "not_found")
        evidence = review.get("evidence")
        quotes = "\n".join(
            item.get("quote", "")
            for item in evidence or []
            if isinstance(item, dict) and isinstance(item.get("quote"), str)
        )
        numbers = re.findall(
            r"(?<!\w)\d+(?:[,.]\d+)*(?:\s?%)?(?!\w)", claim_text or ""
        )
        folded_quotes = quotes.casefold()
        folded_claim = (claim_text or "").casefold()
        review.update(
            {
                "verdict": mapped,
                "confidence": review.get("confidence", "medium"),
                "confidence_reason": review.get("confidence_reason", ""),
                "evidence": evidence or [],
                "signals": {
                    "quote_exact": bool(evidence),
                    "numbers_found": all(number.casefold() in folded_quotes for number in numbers),
                    "hedge_missing": any(
                        term in folded_quotes and term not in folded_claim
                        for term in ("suggest", "may", "post hoc", "informal", "preliminary")
                    ),
                },
                "note": review.get("note", ""),
                "suggested_fix": review.get("suggested_fix", review.get("suggested_text")),
                "reviewer": "grokbot",
                "reviewed_at": review.get("reviewed_at", review.get("suggested_at"))
                or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "status": "pending",
            }
        )
        bind.execute(
            claims.update()
            .where(claims.c.id == claim_id)
            .values(ai_review=review, verdict=None, verdict_source=None, ai_suggestion=None)
        )
    op.create_table(
        "audit_trail",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("actor", sa.String(length=16), nullable=False),
        sa.Column("before", sa.JSON(), nullable=True),
        sa.Column("after", sa.JSON(), nullable=True),
        sa.Column("batch_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_audit_trail_project_id"), "audit_trail", ["project_id"], unique=False)
    op.create_index(op.f("ix_audit_trail_user_id"), "audit_trail", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_audit_trail_user_id"), table_name="audit_trail")
    op.drop_index(op.f("ix_audit_trail_project_id"), table_name="audit_trail")
    op.drop_table("audit_trail")
    op.drop_column("api_keys", "last_used_at")
    op.drop_column("claims", "ai_review")
