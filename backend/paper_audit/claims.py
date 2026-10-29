"""Claim verification helpers (deterministic quote locate + optional LLM support check)."""

from paper_audit.extract import ExtractedClaim
from paper_audit.models import Claim, Paper
from paper_audit.pdf import locate_quote_rects
from paper_audit.screening import RELEVANCE_REASON_MAX, normalize_screening
from paper_audit.support import check_quote_support
from paper_audit.verify import find_number_warnings, locate_quote


def so_what_draft(paper: Paper) -> Claim | None:
    for claim in paper.claims:
        if claim.kind == "draft" and claim.column_name == "So what":
            return claim
    return None


def sync_so_what_from_relevance_reason(paper: Paper) -> None:
    """Keep the So what draft identical to screening relevance_reason."""
    reason = (normalize_screening(paper.screening).get("relevance_reason") or "").strip()
    claim = so_what_draft(paper)
    if claim is None:
        return
    claim.text = reason


def sync_relevance_reason_from_so_what(paper: Paper) -> None:
    claim = so_what_draft(paper)
    if claim is None:
        return
    screening = normalize_screening(paper.screening)
    screening["relevance_reason"] = (claim.text or "")[:RELEVANCE_REASON_MAX]
    paper.screening = screening


def preserve_ai_original_if_needed(
    claim: Claim, new_text: str | None, new_quote: str | None
) -> None:
    """On first human edit to an extract/inference claim, keep the AI version."""
    if claim.kind not in ("extract", "inference") or claim.original_ai_text is not None:
        return
    changing_text = new_text is not None and new_text != claim.text
    changing_quote = new_quote is not None and (new_quote or None) != claim.quote
    if changing_text or changing_quote:
        claim.original_ai_text = claim.text
        claim.original_ai_quote = claim.quote


def claim_from_extracted(
    extracted: ExtractedClaim,
    *,
    position: int,
    paragraph_texts: list[str],
    origin: str = "initial",
) -> Claim:
    if extracted.kind == "extract":
        location = locate_quote(extracted.quote, paragraph_texts)
        status, segments = location.status, location.segments
        warnings = find_number_warnings(extracted.text, extracted.quote)
    else:
        status, segments, warnings = "none", [], []
        if extracted.kind == "inference":
            warnings = find_number_warnings(extracted.text, extracted.quote)
    return Claim(
        position=position,
        column_name=extracted.column,
        kind=extracted.kind,
        text=extracted.text,
        quote=extracted.quote,
        rationale=extracted.rationale,
        verification_status=status,
        quote_support="unchecked",
        highlight_segments=segments,
        highlight_rects=[],
        number_warnings=warnings,
        origin=origin,
    )


def apply_quote_support(claims: list[Claim]) -> None:
    """Batch-label whether each extract claim's quote supports its note.

    Skips claims whose quote was not found in the paper (mark unsupported).
    Degrades to unchecked when the API key is missing or the call fails.
    """
    extract_claims = [claim for claim in claims if claim.kind == "extract"]
    to_check_indices = [
        index
        for index, claim in enumerate(extract_claims)
        if claim.verification_status in ("verified", "verified_loose")
    ]
    check_pairs = [(extract_claims[i].text, extract_claims[i].quote) for i in to_check_indices]
    labeled = check_quote_support(check_pairs) if check_pairs else []
    label_by_index = dict(zip(to_check_indices, labeled))

    for index, claim in enumerate(extract_claims):
        if claim.verification_status == "not_found":
            claim.quote_support = "unsupported"
        else:
            claim.quote_support = label_by_index.get(index, "unchecked")

    for claim in claims:
        if claim.kind != "extract":
            claim.quote_support = "unchecked"


def reverify_claim(
    claim: Claim,
    paper: Paper,
    pdf_bytes: bytes | None = None,
    *,
    update_support: bool = True,
) -> None:
    paragraph_texts = [paragraph.text for paragraph in paper.paragraphs]
    paragraph_pages = [paragraph.page_number for paragraph in paper.paragraphs]

    if claim.kind == "extract":
        location = locate_quote(claim.quote, paragraph_texts)
        claim.verification_status = location.status
        claim.highlight_segments = location.segments
        claim.number_warnings = find_number_warnings(claim.text, claim.quote)
        if (
            pdf_bytes
            and location.status in ("verified", "verified_loose")
            and location.segments
        ):
            claim.highlight_rects = locate_quote_rects(
                pdf_bytes,
                claim.quote,
                paragraph_texts=paragraph_texts,
                paragraph_pages=paragraph_pages,
                segments=location.segments,
            )
        else:
            claim.highlight_rects = []
        if update_support:
            if location.status == "not_found":
                claim.quote_support = "unsupported"
            else:
                apply_quote_support([claim])
        return

    if claim.kind == "inference":
        claim.verification_status = "none"
        claim.highlight_segments = []
        claim.highlight_rects = []
        claim.number_warnings = find_number_warnings(claim.text, claim.quote)
        if update_support:
            claim.quote_support = "unchecked"
        return

    claim.number_warnings = []
    if update_support:
        claim.quote_support = "unchecked"
