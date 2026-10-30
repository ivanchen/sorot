"""Cross-paper audit queue: risk ranking, low-risk bulk accept, progress."""

from dataclasses import dataclass

from app.grokbot_write import ORIGIN_GROKBOT_SUGGESTION, is_ai_pending_review, is_pending_claim_suggestion
from app.models import Claim, Paper

# Higher score = riskier = shown first in the queue.
RISK_NOT_FOUND = 100
RISK_UNSUPPORTED = 80
RISK_PARTIAL = 50
RISK_INFERENCE = 40
RISK_NUMBER_WARNINGS = 30
RISK_LOOSE_QUOTE = 10
RISK_NEW_SUGGESTION = 35


@dataclass(frozen=True)
class RiskInfo:
    score: int
    reasons: list[str]


def claim_risk(claim: Claim) -> RiskInfo:
    score = 0
    reasons: list[str] = []
    review = claim.ai_review if isinstance(claim.ai_review, dict) else {}
    if review.get("status") == "pending":
        score += {
            "incorrect": 1000,
            "not_found": 900,
            "partly_correct": 800,
            "correct": 0,
        }.get(review.get("verdict"), 0)
        score += {"low": 70, "medium": 60, "high": 50}.get(
            review.get("confidence"), 0
        )
        signals = review.get("signals") if isinstance(review.get("signals"), dict) else {}
        score += sum(
            10 for signal in ("quote_exact", "numbers_found") if signals.get(signal) is False
        )
        score += 10 if signals.get("hedge_missing") else 0
        reasons.append("ai_review")
    if claim.verification_status == "not_found":
        score += RISK_NOT_FOUND
        reasons.append("quote_not_found")
    if claim.quote_support == "unsupported":
        score += RISK_UNSUPPORTED
        reasons.append("unsupported")
    elif claim.quote_support == "partial":
        score += RISK_PARTIAL
        reasons.append("partial_support")
    if claim.kind == "inference":
        score += RISK_INFERENCE
        reasons.append("inference")
    if claim.number_warnings:
        score += RISK_NUMBER_WARNINGS
        reasons.append("number_warnings")
    if claim.verification_status == "verified_loose":
        score += RISK_LOOSE_QUOTE
        reasons.append("loose_quote")
    if is_pending_claim_suggestion(claim):
        score += RISK_NEW_SUGGESTION
        reasons.append("new_claim_suggestion")
    return RiskInfo(score=score, reasons=reasons)


def is_low_risk_for_bulk(claim: Claim) -> bool:
    """Safe to propose bulk-accept: quote found and model says quote supports note."""
    if claim.verdict is not None:
        return False
    if is_pending_claim_suggestion(claim):
        return False
    if claim.kind != "extract":
        return False
    if claim.verification_status not in ("verified", "verified_loose"):
        return False
    if claim.quote_support != "supported":
        return False
    if claim.number_warnings:
        return False
    return True


def unaudited_claims(papers: list[Paper]) -> list[tuple[Paper, Claim, RiskInfo]]:
    items: list[tuple[Paper, Claim, RiskInfo]] = []
    for paper in papers:
        for claim in paper.claims:
            # Include never-audited, Grokbot audit pending, and new claim suggestions.
            if is_ai_pending_review(claim) or claim.verdict is None:
                items.append((paper, claim, claim_risk(claim)))
    items.sort(key=lambda row: (-row[2].score, row[0].id, row[1].position, row[1].id))
    return items


def low_risk_candidates(papers: list[Paper]) -> list[tuple[Paper, Claim]]:
    items: list[tuple[Paper, Claim]] = []
    for paper in papers:
        for claim in paper.claims:
            if is_low_risk_for_bulk(claim):
                items.append((paper, claim))
    items.sort(key=lambda row: (row[0].id, row[1].position, row[1].id))
    return items


def _countable(claims: list[Claim]) -> list[Claim]:
    return [claim for claim in claims if claim.origin != ORIGIN_GROKBOT_SUGGESTION]


def paper_progress(paper: Paper) -> dict:
    claims = paper.claims
    countable = _countable(claims)
    total = len(countable)
    human_correct = sum(
        1
        for claim in countable
        if claim.verdict == "correct"
        and claim.verdict_source not in ("bulk", "grokbot", "grokbot_accepted")
    )
    bulk_accepted = sum(1 for claim in countable if claim.verdict_source == "bulk")
    ai_pending = sum(1 for claim in claims if is_ai_pending_review(claim))
    wrong = sum(1 for claim in countable if claim.verdict == "wrong" and claim.verdict_source != "grokbot")
    unsure = sum(1 for claim in countable if claim.verdict == "unsure" and claim.verdict_source != "grokbot")
    human_or_bulk = sum(
        1 for claim in countable if claim.verdict and claim.verdict_source != "grokbot"
    )
    unaudited = sum(
        1 for claim in countable if claim.verdict is None and not is_ai_pending_review(claim)
    )
    return {
        "paper_id": paper.id,
        "title": paper.title or paper.filename,
        "filename": paper.filename,
        "claim_count": total,
        "audited_count": human_or_bulk,
        "unaudited_count": unaudited,
        "ai_pending_review_count": ai_pending,
        "ai_accepted_count": sum(
            1
            for claim in claims
            if isinstance(claim.ai_review, dict) and claim.ai_review.get("status") == "accepted"
            or claim.origin == "grokbot_accepted"
        ),
        "ai_rejected_count": sum(
            1
            for claim in claims
            if isinstance(claim.ai_review, dict) and claim.ai_review.get("status") == "rejected"
        ),
        "human_correct_count": human_correct,
        "bulk_accepted_count": bulk_accepted,
        "wrong_count": wrong,
        "unsure_count": unsure,
        "correct_count": sum(
            1 for claim in countable if claim.verdict == "correct" and claim.verdict_source != "grokbot"
        ),
        "not_found_count": sum(1 for claim in countable if claim.verification_status == "not_found"),
        "complete": total > 0 and unaudited == 0 and ai_pending == 0,
    }


def overall_progress(papers: list[Paper]) -> dict:
    per_paper = [paper_progress(paper) for paper in papers]
    return {
        "paper_count": len(papers),
        "papers_complete": sum(1 for row in per_paper if row["complete"]),
        "claim_count": sum(row["claim_count"] for row in per_paper),
        "audited_count": sum(row["audited_count"] for row in per_paper),
        "unaudited_count": sum(row["unaudited_count"] for row in per_paper),
        "ai_pending_review_count": sum(row["ai_pending_review_count"] for row in per_paper),
        "ai_accepted_count": sum(row["ai_accepted_count"] for row in per_paper),
        "ai_rejected_count": sum(row["ai_rejected_count"] for row in per_paper),
        "human_correct_count": sum(row["human_correct_count"] for row in per_paper),
        "bulk_accepted_count": sum(row["bulk_accepted_count"] for row in per_paper),
        "wrong_count": sum(row["wrong_count"] for row in per_paper),
        "unsure_count": sum(row["unsure_count"] for row in per_paper),
        "low_risk_pending_count": sum(
            1 for paper in papers for claim in paper.claims if is_low_risk_for_bulk(claim)
        ),
        "papers": per_paper,
    }
