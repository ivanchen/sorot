"""Quote verification for RAG answers using app.verify.locate_quote."""

from __future__ import annotations

from app.verify import locate_quote


def verify_citations(citations: list[dict], paper_paragraphs: dict[int, list[str]]) -> list[dict]:
    verified: list[dict] = []
    for cite in citations:
        paper_id = cite.get("paper_id")
        quote = cite.get("quote", "")
        paras = paper_paragraphs.get(paper_id, [])
        loc = locate_quote(quote, paras) if (quote and paras) else None
        status = loc.status if loc is not None else "not_found"
        verified.append({**cite, "verification_status": status})
    return verified
