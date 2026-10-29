"""Cross-paper audit queue: risk ranking, low-risk bulk accept, progress."""

from dataclasses import dataclass

from paper_audit.models import Claim, Paper

# Higher score = riskier = shown first in the queue.
RISK_NOT_FOUND = 100
RISK_UNSUPPORTED = 80
RISK_PARTIAL = 50
RISK_INFERENCE = 40
RISK_NUMBER_WARNINGS = 30
RISK_LOOSE_QUOTE = 10


@dataclass(frozen=True)
class RiskInfo:
    score: int
    reasons: list[str]


def claim_risk(claim: Claim) -> RiskInfo:
    score = 0
    reasons: list[str] = []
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
    return RiskInfo(score=score, reasons=reasons)


def is_low_risk_for_bulk(claim: Claim) -> bool:
    """Safe to propose bulk-accept: quote found and model says quote supports note."""
    if claim.verdict is not None:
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
            if claim.verdict is None:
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


def paper_progress(paper: Paper) -> dict:
    claims = paper.claims
    total = len(claims)
    human_correct = sum(
        1 for claim in claims if claim.verdict == "correct" and claim.verdict_source != "bulk"
    )
    bulk_accepted = sum(1 for claim in claims if claim.verdict_source == "bulk")
    wrong = sum(1 for claim in claims if claim.verdict == "wrong")
    unsure = sum(1 for claim in claims if claim.verdict == "unsure")
    audited = sum(1 for claim in claims if claim.verdict)
    unaudited = total - audited
    return {
        "paper_id": paper.id,
        "title": paper.title or paper.filename,
        "filename": paper.filename,
        "claim_count": total,
        "audited_count": audited,
        "unaudited_count": unaudited,
        "human_correct_count": human_correct,
        "bulk_accepted_count": bulk_accepted,
        "wrong_count": wrong,
        "unsure_count": unsure,
        "correct_count": sum(1 for claim in claims if claim.verdict == "correct"),
        "not_found_count": sum(1 for claim in claims if claim.verification_status == "not_found"),
        "complete": total > 0 and unaudited == 0,
    }


def overall_progress(papers: list[Paper]) -> dict:
    per_paper = [paper_progress(paper) for paper in papers]
    return {
        "paper_count": len(papers),
        "papers_complete": sum(1 for row in per_paper if row["complete"]),
        "claim_count": sum(row["claim_count"] for row in per_paper),
        "audited_count": sum(row["audited_count"] for row in per_paper),
        "unaudited_count": sum(row["unaudited_count"] for row in per_paper),
        "human_correct_count": sum(row["human_correct_count"] for row in per_paper),
        "bulk_accepted_count": sum(row["bulk_accepted_count"] for row in per_paper),
        "wrong_count": sum(row["wrong_count"] for row in per_paper),
        "unsure_count": sum(row["unsure_count"] for row in per_paper),
        "low_risk_pending_count": sum(
            1 for paper in papers for claim in paper.claims if is_low_risk_for_bulk(claim)
        ),
        "papers": per_paper,
    }
