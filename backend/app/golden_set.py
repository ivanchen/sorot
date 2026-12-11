"""Golden set snapshotting from human-audited claims."""

from __future__ import annotations

import hashlib

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import VERDICTS, Claim, GoldenItem, Paper, User


def expected_label(human_verdict: str) -> str:
    if human_verdict == "correct":
        return "correct"
    if human_verdict == "wrong":
        return "incorrect"
    return "not_found"


def _assign_split(claim_id: int, dev_ratio: float, seed: int) -> str:
    digest = hashlib.sha256(f"{seed}:{claim_id}".encode("utf-8")).digest()
    bucket = int.from_bytes(digest[:4], "big") / 0xFFFFFFFF
    return "dev" if bucket < dev_ratio else "test"


def snapshot_golden_items(
    db: Session,
    user: User,
    *,
    dataset: str = "claims_v1",
    project_id: int | None = None,
    dev_ratio: float = 0.3,
    seed: int = 7,
) -> dict:
    paper_stmt = (
        select(Paper)
        .where(Paper.user_id == user.id)
        .options(selectinload(Paper.paragraphs), selectinload(Paper.claims))
    )
    if project_id is not None:
        paper_stmt = paper_stmt.where(Paper.project_id == project_id)
    papers = list(db.scalars(paper_stmt))

    existing_ids = set(
        db.scalars(
            select(GoldenItem.source_claim_id).where(
                GoldenItem.user_id == user.id,
                GoldenItem.dataset == dataset,
                GoldenItem.source_claim_id.is_not(None),
            )
        )
    )

    created = 0
    skipped = 0
    dev_count = 0
    test_count = 0

    for paper in papers:
        paragraphs_payload = [
            {"position": p.position, "page_number": p.page_number, "text": p.text}
            for p in paper.paragraphs
        ]
        for claim in paper.claims:
            if claim.origin == "grokbot_suggestion":
                continue
            if claim.verdict_source != "human" or claim.verdict not in VERDICTS:
                continue
            if claim.id in existing_ids:
                skipped += 1
                continue

            split = _assign_split(claim.id, dev_ratio, seed)
            item = GoldenItem(
                user_id=user.id,
                dataset=dataset,
                source_claim_id=claim.id,
                paper_title=paper.title or paper.filename,
                column_name=claim.column_name,
                kind=claim.kind,
                claim_text=claim.original_ai_text if claim.original_ai_text is not None else claim.text,
                claim_quote=(
                    claim.original_ai_quote
                    if claim.original_ai_quote is not None
                    else claim.quote
                ),
                paragraphs=paragraphs_payload,
                human_verdict=claim.verdict,
                split=split,
            )
            db.add(item)
            existing_ids.add(claim.id)
            created += 1
            if split == "dev":
                dev_count += 1
            else:
                test_count += 1

    db.commit()
    return {"created": created, "skipped": skipped, "dev": dev_count, "test": test_count}
