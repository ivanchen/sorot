"""Per-column summary text for a paper (user-editable export notes)."""

from paper_audit.models import COLUMN_NAMES, Claim, Paper


def auto_column_summary(claims: list[Claim], column: str) -> str:
    """Join claim texts the user marked correct for this column."""
    return " ".join(claim.text.strip() for claim in claims if claim.column_name == column and claim.verdict == "correct")


def merged_column_summaries(paper: Paper) -> dict[str, str]:
    """Saved summaries with auto-fill for columns the user has not written yet."""
    saved = dict(paper.column_summaries or {})
    merged: dict[str, str] = {}
    for column in COLUMN_NAMES:
        text = (saved.get(column) or "").strip()
        if not text:
            text = auto_column_summary(paper.claims, column)
        merged[column] = text
    return merged


def summaries_from_correct_claims(paper: Paper) -> dict[str, str]:
    """Replace saved column answers with joined notes marked Correct."""
    return {column: auto_column_summary(paper.claims, column) for column in COLUMN_NAMES}


def column_is_audited(claims: list[Claim], column: str) -> bool:
    column_claims = [claim for claim in claims if claim.column_name == column]
    return bool(column_claims) and all(claim.verdict for claim in column_claims)
