"""FastAPI app: JSON API under /api, static frontend at /."""

import csv
import hashlib
import io
import json
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import unquote

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from starlette.middleware.sessions import SessionMiddleware

from app import eval_runner, extract, sample
from app.llm_trace import TraceContext, trace_context
from app.routers import evals as evals_router
from app.audit_queue import (
    is_low_risk_for_bulk,
    low_risk_candidates,
    overall_progress,
    unaudited_claims,
)
from app.claims import (
    apply_quote_support,
    claim_from_extracted,
    preserve_ai_original_if_needed,
    reverify_claim,
    sync_relevance_reason_from_so_what,
    sync_so_what_from_relevance_reason,
)
from app.columns import merged_column_summaries, summaries_from_correct_claims
from app import gap_review
from app.auth import current_user, grokbot_user, verify_password
from app.config import settings
from app.db import get_db
from app.export import bibliography_bib, paper_markdown, review_csv, review_markdown
from app.models import (
    ApiKey,
    AuditTrail,
    COLUMN_NAMES,
    VERDICTS,
    Claim,
    Paper,
    Paragraph,
    Project,
    User,
    utc_now,
)
from app import pdf_storage
from app.pdf import ParsedParagraph, PdfParseError, parse_pdf
from app.project_prompt import blank_question, compose_project_prompt
from app.relevance_rescore import has_human_screening_edit, rescore_queue
from app.projects import lock_question, normalize_question, update_question
from app import column_extract, screening_extract
from app.ai_prompts import PROMPT_IDS, prompts_catalog, system_prompt_for
from app.screening import is_discarded, merge_screening_update, normalize_screening, screening_options
from app.grokbot_write import (
    BULK_MAX_ITEMS,
    ORIGIN_GROKBOT_SUGGESTION,
    GrokbotWriteError,
    accept_claim_review,
    accept_claim_suggestion,
    accept_new_claim_suggestion,
    accept_screening_suggestion,
    apply_claim_audit,
    apply_screening_suggestion,
    audit_progress as grokbot_audit_progress_counts,
    check_rate_limit,
    clear_claim_grokbot_suggestion,
    clear_screening_suggestion,
    completeness_checklist_for,
    create_claim_suggestions,
    edit_claim_review,
    is_ai_pending_review,
    is_pending_claim_suggestion,
    new_batch_id,
    reject_claim_review,
    reject_claim_suggestion,
    reject_new_claim_suggestion,
    reject_screening_suggestion,
    set_project_completeness_checklist,
    so_what_text,
    utc_iso_now,
    undo_claim_suggestions,
)

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    if get_db not in application.dependency_overrides:
        eval_runner.mark_interrupted_runs()
        jobs = rescore_queue.start_all()
        logger.info("Queued relevance rescoring for %s project(s)", len(jobs))
    yield


app = FastAPI(title="Sorot", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware, secret_key=settings.session_secret, same_site="lax", max_age=14 * 24 * 3600
)

GROKBOT_MAX_BODY_BYTES = 5 * 1024 * 1024
GROKBOT_PDF_UPLOAD_MAX_BODY_BYTES = 25 * 1024 * 1024


def grokbot_max_body_bytes(path: str, method: str) -> int:
    """JSON Grokbot writes stay at 5 MB; PDF upload may be larger."""
    if method.upper() == "POST" and path.startswith("/api/grokbot/v1/projects/"):
        parts = path.rstrip("/").split("/")
        # /api/grokbot/v1/projects/{id}/papers
        if len(parts) == 7 and parts[5].isdigit() and parts[6] == "papers":
            return GROKBOT_PDF_UPLOAD_MAX_BODY_BYTES
    return GROKBOT_MAX_BODY_BYTES


class GrokbotBodyLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope.get("path", "").startswith("/api/grokbot/v1/"):
            await self.app(scope, receive, send)
            return

        limit = grokbot_max_body_bytes(scope.get("path", ""), scope.get("method", "GET"))
        headers = dict(scope.get("headers", []))
        content_length = headers.get(b"content-length")
        if content_length:
            try:
                if int(content_length) > limit:
                    await self._reject(send, limit)
                    return
            except ValueError:
                await self._reject(send, limit)
                return

        chunks = []
        size = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > limit:
                await self._reject(send, limit)
                return
            chunks.append(message)
            if not message.get("more_body", False):
                break

        index = 0

        async def replay():
            nonlocal index
            if index < len(chunks):
                message = chunks[index]
                index += 1
                return message
            return {"type": "http.request", "body": b"", "more_body": False}

        await self.app(scope, replay, send)

    @staticmethod
    async def _reject(send, limit: int = GROKBOT_MAX_BODY_BYTES):
        mb = max(1, limit // (1024 * 1024))
        body = f'{{"detail":"Request body exceeds {mb} MB."}}'.encode()
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
            }
        )
        await send({"type": "http.response.body", "body": body})


app.add_middleware(GrokbotBodyLimitMiddleware)


# ---------- request bodies ----------


class LoginRequest(BaseModel):
    username: str
    password: str


class ProjectCreateRequest(BaseModel):
    title: str = "Untitled project"


class ProjectUpdateRequest(BaseModel):
    title: str | None = None


class QuestionUpdateRequest(BaseModel):
    why: str | None = None
    rq: str | None = None
    plan: str | None = None
    hyp: str | None = None
    validation: str | None = None
    falsify: str | None = None
    amend: bool = False
    reason: str = ""


class ClaimUpdateRequest(BaseModel):
    verdict: str | None = None
    text: str | None = None
    quote: str | None = None
    reverify: bool = False


class ColumnSummariesRequest(BaseModel):
    summaries: dict[str, str]


class CompletenessReviewRequest(BaseModel):
    summaries: dict[str, str] | None = None
    add_suggestions: bool = True


class AiPromptsUpdateRequest(BaseModel):
    overrides: dict[str, str | None] = {}


class PaperScreeningUpdateRequest(BaseModel):
    venue: str | None = None
    venue_other: str | None = None
    venue_trusted: str | None = None
    peer_reviewed: str | None = None
    categories: list[str] | None = None
    relevance: int | None = None
    relevance_reason: str | None = None
    decision: str | None = None
    apply_venue_defaults: bool = False


class PaperYearUpdateRequest(BaseModel):
    model_config = {
        "json_schema_extra": {"examples": [{"year": "2021"}]}
    }

    year: str = Field(max_length=16, description="Corrected publication year; use an empty string to clear.")


class BulkAcceptRequest(BaseModel):
    claim_ids: list[int]


class BulkUndoRequest(BaseModel):
    claim_ids: list[int] | None = None


class GrokbotEvidenceItem(BaseModel):
    paragraph: int
    page: int
    quote: str


class GrokbotClaimAuditBody(BaseModel):
    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "verdict": "partly_correct",
                    "confidence": "medium",
                    "confidence_reason": "The cited result is accurate, but it omits an important limitation.",
                    "evidence": [{"paragraph": 2, "page": 3, "quote": "The study was exploratory."}],
                    "signals": {"quote_exact": True, "numbers_found": True, "hedge_missing": False},
                    "note": "The claim overstates the strength of the result.",
                    "suggested_fix": "The exploratory study suggests a possible improvement.",
                    "column_flag": "Finding",
                }
            ]
        }
    }

    verdict: Literal["correct", "partly_correct", "incorrect", "not_found"] = Field(
        examples=["partly_correct"]
    )
    confidence: Literal["high", "medium", "low"] = Field(default="medium", examples=["medium"])
    confidence_reason: str = Field(default="", max_length=2000)
    evidence: list[GrokbotEvidenceItem] | None = None
    signals: dict[str, bool] | None = None
    note: str | None = None
    suggested_fix: str | None = None
    # Legacy clients may still send this field.
    suggested_text: str | None = None
    column_flag: str | None = None


class GrokbotBulkClaimAuditItem(GrokbotClaimAuditBody):
    paper_id: int
    claim_id: int


class GrokbotBulkClaimAuditBody(BaseModel):
    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "items": [
                        {
                            "paper_id": 12,
                            "claim_id": 45,
                            "verdict": "correct",
                            "confidence": "high",
                            "evidence": [{"paragraph": 0, "page": 1, "quote": "Exact sentence from the paper."}],
                        }
                    ]
                }
            ]
        }
    }

    items: list[GrokbotBulkClaimAuditItem] = Field(max_length=BULK_MAX_ITEMS)


class GrokbotBatchUndoBody(BaseModel):
    batch_id: str = Field(min_length=1, max_length=64, examples=["gb_example_batch"])


class GrokbotScreeningSuggestionBody(BaseModel):
    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "decision": "core",
                    "relevance": 3,
                    "confidence": "high",
                    "reason": "Directly studies the review question.",
                    "evidence": [{"paragraph": 0, "page": 1, "quote": "Exact supporting quote."}],
                }
            ]
        }
    }

    decision: Literal["core", "backup", "discard"] = Field(examples=["core"])
    relevance: Literal[0, 1, 2, 3] | None = None
    confidence: Literal["high", "medium", "low"] = "medium"
    reason: str = ""
    evidence: list[GrokbotEvidenceItem] | None = None


class GrokbotBulkScreeningItem(GrokbotScreeningSuggestionBody):
    paper_id: int


class GrokbotBulkScreeningBody(BaseModel):
    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "items": [
                        {
                            "paper_id": 12,
                            "decision": "core",
                            "relevance": 3,
                            "confidence": "high",
                            "reason": "Directly studies the review question.",
                            "evidence": [
                                {"paragraph": 2, "page": 3, "quote": "Exact text from the paper."}
                            ],
                        }
                    ]
                }
            ]
        }
    }

    items: list[GrokbotBulkScreeningItem] = Field(max_length=BULK_MAX_ITEMS)


class ClaimAiAcceptBody(BaseModel):
    model_config = {
        "json_schema_extra": {"examples": [{"verdict": "correct"}, {}]}
    }

    verdict: str | None = None
    apply_suggested_text: bool = False


class ClaimAiReviewEditBody(BaseModel):
    model_config = {
        "json_schema_extra": {
            "examples": [{"text": "Edited claim wording.", "quote": "Exact text from the paper."}]
        }
    }

    text: str | None = None
    quote: str | None = None
    verdict: Literal["correct", "wrong", "unsure"] | None = None


class BulkAiReviewAcceptBody(BaseModel):
    model_config = {
        "json_schema_extra": {"examples": [{"claim_ids": [45, 46]}]}
    }

    claim_ids: list[int] = Field(min_length=1, max_length=BULK_MAX_ITEMS)


class BulkAiReviewUndoBody(BaseModel):
    model_config = {
        "json_schema_extra": {"examples": [{"batch_id": "gb_example_batch"}]}
    }

    batch_id: str = Field(min_length=1, max_length=64)


class RankingItem(BaseModel):
    paper_id: int
    review_rank: int | None = None
    closeness_pct: int | None = None
    closeness_rationale: str | None = None
    bib_selected: bool | None = None


class RankingsUpdateBody(BaseModel):
    items: list[RankingItem]


class GrokbotRankingItem(BaseModel):
    paper_id: int
    review_rank: int | None = None
    closeness_pct: int | None = None
    closeness_rationale: str | None = None


class GrokbotRankingsUpdateBody(BaseModel):
    items: list[GrokbotRankingItem]


class GrokbotClaimSuggestionItem(BaseModel):
    column: str
    kind: str = "extract"
    text: str
    evidence: list[GrokbotEvidenceItem] | None = None
    reason: str | None = None
    checklist_item: str | None = None
    confidence: Literal["high", "medium", "low"] = "medium"


class GrokbotClaimSuggestionsBody(BaseModel):
    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "items": [
                        {
                            "column": "Method",
                            "kind": "extract",
                            "text": "Recruitment used mailing lists.",
                            "evidence": [
                                {"paragraph": 2, "page": 3, "quote": "Exact text from the paper."}
                            ],
                            "reason": "Recruitment details are missing.",
                            "checklist_item": "participants (n, siapa, rekrutmen)",
                            "confidence": "medium",
                        }
                    ]
                }
            ]
        }
    }

    items: list[GrokbotClaimSuggestionItem] = Field(max_length=BULK_MAX_ITEMS)


class CompletenessChecklistUpdateBody(BaseModel):
    completeness_checklist: dict[str, list[str]]


# ---------- serialization ----------


def claim_to_dict(claim: Claim) -> dict:
    suggestion = claim.ai_suggestion if isinstance(claim.ai_suggestion, dict) else None
    review = claim.ai_review if isinstance(claim.ai_review, dict) else None
    pending_suggestion = is_pending_claim_suggestion(claim)
    return {
        "id": claim.id,
        "paper_id": claim.paper_id,
        "column": claim.column_name,
        "kind": claim.kind,
        "text": claim.text,
        "quote": claim.quote,
        "original_ai_text": claim.original_ai_text,
        "original_ai_quote": claim.original_ai_quote,
        "rationale": claim.rationale,
        "verification_status": claim.verification_status,
        "quote_support": claim.quote_support,
        "highlight_segments": claim.highlight_segments,
        "highlight_rects": claim.highlight_rects,
        "number_warnings": claim.number_warnings,
        "verdict": claim.verdict,
        "verdict_source": claim.verdict_source,
        "ai_suggestion": suggestion,
        "ai_review": review,
        "suggested_by": (review or suggestion or {}).get("reviewer")
        or (suggestion or {}).get("suggested_by"),
        "suggested_at": (review or suggestion or {}).get("reviewed_at")
        or (suggestion or {}).get("suggested_at"),
        "batch_id": (review or suggestion or {}).get("batch_id"),
        "origin": claim.origin,
        "ai_pending_review": is_ai_pending_review(claim),
        "status_label": (
            "AI-suggested, pending review"
            if pending_suggestion
            else "AI review, pending human decision"
            if review and review.get("status") == "pending"
            else None
        ),
    }


def queue_item_dict(paper: Paper, claim: Claim, risk_score: int, reasons: list[str]) -> dict:
    return {
        **claim_to_dict(claim),
        "paper_id": paper.id,
        "paper_title": paper.title or paper.filename,
        "paper_filename": paper.filename,
        "risk_score": risk_score,
        "risk_reasons": reasons,
    }


def paper_summary(paper: Paper) -> dict:
    countable = [claim for claim in paper.claims if claim.origin != ORIGIN_GROKBOT_SUGGESTION]
    human_or_bulk = sum(1 for claim in countable if claim.verdict)
    ai_pending = sum(1 for claim in paper.claims if is_ai_pending_review(claim))
    unaudited = sum(
        1 for claim in countable if claim.verdict is None and not is_ai_pending_review(claim)
    )
    bulk_accepted = sum(1 for claim in countable if claim.verdict_source == "bulk")
    screening = normalize_screening(paper.screening)
    return {
        "id": paper.id,
        "filename": paper.filename,
        "title": paper.title,
        "authors": paper.authors,
        "year": paper.year,
        "bib_selected": paper.bib_selected,
        "claim_count": len(countable),
        "audited_count": human_or_bulk,
        "unaudited_count": unaudited,
        "ai_pending_review_count": ai_pending,
        "ai_accepted_count": sum(
            1 for claim in paper.claims if (claim.ai_review or {}).get("status") == "accepted"
        ),
        "ai_rejected_count": sum(
            1 for claim in paper.claims if (claim.ai_review or {}).get("status") == "rejected"
        ),
        "correct_count": sum(
            1
            for claim in countable
            if claim.verdict == "correct"
        ),
        "bulk_accepted_count": bulk_accepted,
        "human_correct_count": sum(
            1
            for claim in countable
            if claim.verdict == "correct" and claim.verdict_source not in ("bulk", "grokbot_accepted")
        ),
        "not_found_count": sum(1 for claim in countable if claim.verification_status == "not_found"),
        "screening": screening,
        "relevance": screening["relevance"],
        "relevance_reason": screening["relevance_reason"],
        "relevance_basis": screening["relevance_basis"],
        "relevance_rubric_version": screening["relevance_rubric_version"],
        "review_rank": paper.review_rank,
        "closeness_pct": paper.closeness_pct,
        "closeness_rationale": paper.closeness_rationale,
        "created_at": paper.created_at.isoformat(),
    }


def paper_detail(paper: Paper) -> dict:
    return {
        **paper_summary(paper),
        "has_pdf": pdf_storage.has_pdf(paper.id),
        "paragraphs": [
            {"page_number": paragraph.page_number, "text": paragraph.text} for paragraph in paper.paragraphs
        ],
        "claims": [claim_to_dict(claim) for claim in paper.claims],
        "column_summaries": dict(paper.column_summaries or {}),
    }


def project_summary(project: Project) -> dict:
    papers = project.papers
    paper_count = len(papers)
    audited_papers = 0
    for paper in papers:
        if is_discarded(paper.screening):
            continue
        countable = [c for c in paper.claims if c.origin != ORIGIN_GROKBOT_SUGGESTION]
        if countable and all(claim.verdict for claim in countable) and not any(
            is_ai_pending_review(claim) for claim in paper.claims
        ):
            audited_papers += 1
    q = normalize_question(project.question)
    return {
        "id": project.id,
        "title": project.title,
        "question_locked": bool(q.get("locked_at")),
        "paper_count": paper_count,
        "papers_fully_audited": audited_papers,
        "created_at": project.created_at.isoformat(),
        "updated_at": project.updated_at.isoformat(),
    }


def project_detail(project: Project) -> dict:
    q = normalize_question(project.question)
    return {
        **project_summary(project),
        "question": q,
        "settings": {
            "completeness_checklist": completeness_checklist_for(project),
        },
    }


# ---------- helpers ----------


def owned_project(db: Session, user: User, project_id: int) -> Project:
    project = db.scalar(
        select(Project)
        .where(Project.id == project_id, Project.user_id == user.id)
        .options(selectinload(Project.papers).selectinload(Paper.claims))
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def owned_paper(db: Session, user: User, project_id: int, paper_id: int) -> Paper:
    paper = db.scalar(
        select(Paper)
        .where(Paper.id == paper_id, Paper.project_id == project_id, Paper.user_id == user.id)
        .options(selectinload(Paper.paragraphs), selectinload(Paper.claims))
    )
    if paper is None:
        raise HTTPException(status_code=404, detail="Paper not found")
    return paper


def project_papers(db: Session, project: Project) -> list[Paper]:
    return list(
        db.scalars(
            select(Paper)
            .where(Paper.project_id == project.id)
            .options(selectinload(Paper.paragraphs), selectinload(Paper.claims))
            .order_by(Paper.created_at, Paper.id)
        )
    )


def owned_claim(db: Session, user: User, project_id: int, claim_id: int) -> tuple[Paper, Claim]:
    claim = db.scalar(
        select(Claim)
        .join(Paper)
        .where(
            Claim.id == claim_id,
            Paper.project_id == project_id,
            Paper.user_id == user.id,
        )
        .options(selectinload(Claim.paper).selectinload(Paper.paragraphs))
    )
    if claim is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    paper = claim.paper
    return paper, claim


def grokbot_owned_project(db: Session, user: User, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.user_id != user.id:
        raise HTTPException(status_code=403, detail="Project belongs to another user")
    return owned_project(db, user, project_id)


def grokbot_owned_paper(db: Session, user: User, project_id: int, paper_id: int) -> Paper:
    grokbot_owned_project(db, user, project_id)
    paper = db.scalar(
        select(Paper).where(Paper.id == paper_id, Paper.project_id == project_id)
    )
    if paper is None:
        raise HTTPException(status_code=404, detail="Paper not found")
    if paper.user_id != user.id:
        raise HTTPException(status_code=403, detail="Paper belongs to another user")
    return owned_paper(db, user, project_id, paper_id)


def record_audit(
    db: Session,
    *,
    user: User,
    project_id: int,
    entity_type: str,
    entity_id: int,
    action: str,
    actor: str,
    before: dict | None = None,
    after: dict | None = None,
    batch_id: str | None = None,
) -> None:
    db.add(
        AuditTrail(
            user_id=user.id,
            project_id=project_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            actor=actor,
            before_data=before,
            after_data=after,
            batch_id=batch_id,
            created_at=utc_now(),
        )
    )


def _apply_rankings(
    db: Session,
    user: User,
    project_id: int,
    body: RankingsUpdateBody | GrokbotRankingsUpdateBody,
) -> dict:
    owned_project(db, user, project_id)
    updated = []
    for item in body.items:
        paper = owned_paper(db, user, project_id, item.paper_id)
        if item.review_rank is not None and item.review_rank < 1:
            raise HTTPException(status_code=422, detail="review_rank must be >= 1")
        if item.closeness_pct is not None and not (0 <= item.closeness_pct <= 100):
            raise HTTPException(status_code=422, detail="closeness_pct must be 0–100")
        if item.review_rank is not None:
            paper.review_rank = item.review_rank
        if item.closeness_pct is not None:
            paper.closeness_pct = item.closeness_pct
        if item.closeness_rationale is not None:
            paper.closeness_rationale = item.closeness_rationale[:4000]
        elif paper.closeness_rationale is None:
            paper.closeness_rationale = so_what_text(paper)[:4000] or None
        bib_selected = getattr(item, "bib_selected", None)
        if bib_selected is not None and paper.bib_selected != bib_selected:
            before = {"bib_selected": paper.bib_selected}
            paper.bib_selected = bib_selected
            record_audit(
                db,
                user=user,
                project_id=project_id,
                entity_type="paper",
                entity_id=paper.id,
                action="bibliography_selection_updated",
                actor="human",
                before=before,
                after={"bib_selected": paper.bib_selected},
            )
        updated.append(paper_summary(paper))
    db.commit()
    return {"papers": updated}


def apply_highlight_rects(paper: Paper, pdf_bytes: bytes) -> None:
    for claim in paper.claims:
        if claim.verification_status in ("verified", "verified_loose") and claim.highlight_segments:
            # Rects only — quote_support is set once at extraction / claim edit time.
            reverify_claim(claim, paper, pdf_bytes, update_support=False)
        else:
            claim.highlight_rects = []


def save_paper(
    db: Session,
    user: User,
    project: Project,
    filename: str,
    paragraphs: list[ParsedParagraph],
    extraction: extract.Extraction,
    pdf_bytes: bytes | None = None,
) -> Paper:
    paragraph_texts = [paragraph.text for paragraph in paragraphs]
    paper = Paper(
        user_id=user.id,
        project_id=project.id,
        filename=filename[:255],
        title=extraction.title[:512],
        authors=extraction.authors[:1024],
        year=extraction.year[:16],
    )
    paper.paragraphs = [
        Paragraph(position=index, page_number=paragraph.page_number, text=paragraph.text)
        for index, paragraph in enumerate(paragraphs)
    ]
    claims = [
        claim_from_extracted(extracted, position=index, paragraph_texts=paragraph_texts)
        for index, extracted in enumerate(extraction.claims)
    ]
    apply_quote_support(claims)
    paper.claims = claims
    paper.screening = screening_extract.suggest_screening_or_blank(
        paragraphs,
        compose_project_prompt(project),
        system_prompt=system_prompt_for(user.ai_prompts, "screening"),
    )
    sync_so_what_from_relevance_reason(paper)
    db.add(paper)
    db.commit()
    paper = owned_paper(db, user, project.id, paper.id)
    if pdf_bytes is not None:
        pdf_storage.save_pdf(paper.id, pdf_bytes)
        apply_highlight_rects(paper, pdf_bytes)
        db.commit()
        paper = owned_paper(db, user, project.id, paper.id)
    return paper


def extract_and_save_pdf(
    db: Session, user: User, project: Project, file: UploadFile
) -> dict:
    pdf_bytes = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(pdf_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="PDF is larger than 50 MB")
    try:
        paragraphs = parse_pdf(pdf_bytes)
    except PdfParseError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    try:
        with trace_context(
            TraceContext(
                purpose="extraction",
                user_id=user.id,
                project_id=project.id,
                prompt_id="extraction",
            )
        ):
            extraction = extract.run_extraction(
                paragraphs,
                compose_project_prompt(project),
                system_prompt=system_prompt_for(user.ai_prompts, "extraction"),
            )
    except extract.ExtractionError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    paper = save_paper(
        db, user, project, file.filename or "paper.pdf", paragraphs, extraction, pdf_bytes
    )
    record_audit(
        db,
        user=user,
        project_id=project.id,
        entity_type="paper",
        entity_id=paper.id,
        action="paper_extracted",
        actor="deepseek",
        before=None,
        after={"title": paper.title, "filename": paper.filename, "claim_count": len(paper.claims)},
    )
    for claim in paper.claims:
        record_audit(
            db,
            user=user,
            project_id=project.id,
            entity_type="claim",
            entity_id=claim.id,
            action="claim_extracted",
            actor="deepseek",
            after=claim_to_dict(claim),
        )
    db.commit()
    return paper_detail(paper)


def delete_project_papers(db: Session, project: Project) -> None:
    for paper in list(project.papers):
        pdf_storage.delete_pdf(paper.id)
        db.delete(paper)


# ---------- auth ----------


@app.post("/api/login")
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)) -> dict:
    user = db.scalar(select(User).where(User.username == body.username))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Wrong username or password")
    request.session["user_id"] = user.id
    return {"username": user.username}


@app.post("/api/logout")
def logout(request: Request) -> dict:
    request.session.clear()
    return {"ok": True}


@app.get("/api/me")
def me(user: User = Depends(current_user)) -> dict:
    return {"username": user.username}


@app.get("/api/status")
def status(user: User = Depends(current_user)) -> dict:
    return {"llm_configured": extract.credentials_configured(), "model": settings.deepseek_model}


@app.get("/api/screening-options")
def get_screening_options(user: User = Depends(current_user)) -> dict:
    return screening_options()


@app.get("/api/ai-prompts")
def get_ai_prompts(user: User = Depends(current_user)) -> dict:
    return {"prompts": prompts_catalog(user.ai_prompts)}


@app.put("/api/ai-prompts")
def update_ai_prompts(
    body: AiPromptsUpdateRequest, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    stored = dict(user.ai_prompts) if isinstance(user.ai_prompts, dict) else {}
    for key, value in body.overrides.items():
        if key not in PROMPT_IDS:
            continue
        if value is None or (isinstance(value, str) and not value.strip()):
            stored.pop(key, None)
        elif isinstance(value, str):
            stored[key] = value.strip()
        else:
            raise HTTPException(status_code=422, detail=f"Prompt {key} must be a string.")
    user.ai_prompts = stored
    db.commit()
    db.refresh(user)
    return {"prompts": prompts_catalog(user.ai_prompts)}


@app.get("/api/integrations/grokbot/api-key")
def get_grokbot_api_key(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    key = db.scalar(
        select(ApiKey)
        .where(ApiKey.user_id == user.id, ApiKey.revoked_at.is_(None))
        .order_by(ApiKey.created_at.desc(), ApiKey.id.desc())
    )
    activity = list(
        db.scalars(
            select(AuditTrail)
            .where(AuditTrail.user_id == user.id, AuditTrail.actor == "grokbot")
            .order_by(AuditTrail.created_at.desc(), AuditTrail.id.desc())
            .limit(10)
        )
    )
    return {
        "active_key": (
            {
                "prefix": key.prefix,
                "created_at": key.created_at.isoformat() + "Z",
                "last_used_at": key.last_used_at.isoformat() + "Z" if key.last_used_at else None,
            }
            if key
            else None
        ),
        "recent_activity": [
            {
                "entity_type": event.entity_type,
                "entity_id": event.entity_id,
                "action": event.action,
                "batch_id": event.batch_id,
                "created_at": event.created_at.isoformat() + "Z",
            }
            for event in activity
        ],
    }


@app.post("/api/integrations/grokbot/api-key")
def create_grokbot_api_key(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    now = utc_now()
    db.query(ApiKey).filter(ApiKey.user_id == user.id, ApiKey.revoked_at.is_(None)).update(
        {ApiKey.revoked_at: now}, synchronize_session=False
    )
    token = f"sorot_grok_{secrets.token_urlsafe(32)}"
    key = ApiKey(
        user_id=user.id,
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        prefix=token[:16],
        created_at=now,
    )
    db.add(key)
    db.commit()
    return {"api_key": token, "prefix": key.prefix, "created_at": now.isoformat() + "Z"}


@app.delete("/api/integrations/grokbot/api-key")
def revoke_grokbot_api_key(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    db.query(ApiKey).filter(ApiKey.user_id == user.id, ApiKey.revoked_at.is_(None)).update(
        {ApiKey.revoked_at: utc_now()}, synchronize_session=False
    )
    db.commit()
    return {"ok": True}


# ---------- projects ----------


@app.get("/api/projects")
def list_projects(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    projects = list(
        db.scalars(
            select(Project)
            .where(Project.user_id == user.id)
            .options(selectinload(Project.papers).selectinload(Paper.claims))
            .order_by(Project.updated_at.desc(), Project.id.desc())
        )
    )
    return [project_summary(project) for project in projects]


@app.post("/api/projects")
def create_project(
    body: ProjectCreateRequest, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    title = (body.title or "Untitled project").strip()[:255] or "Untitled project"
    project = Project(user_id=user.id, title=title, question=blank_question(), settings={})
    db.add(project)
    db.commit()
    project = owned_project(db, user, project.id)
    return project_detail(project)


@app.get("/api/projects/{project_id}")
def get_project(project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return project_detail(owned_project(db, user, project_id))


@app.put("/api/projects/{project_id}")
def update_project_meta(
    project_id: int,
    body: ProjectUpdateRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    project = grokbot_owned_project(db, user, project_id)
    if body.title is not None:
        project.title = body.title.strip()[:255] or project.title
    db.commit()
    return project_detail(owned_project(db, user, project_id))


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    project = owned_project(db, user, project_id)
    delete_project_papers(db, project)
    db.delete(project)
    db.commit()
    return {"ok": True}


@app.put("/api/projects/{project_id}/question")
def put_project_question(
    project_id: int,
    body: QuestionUpdateRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    project = owned_project(db, user, project_id)
    update_question(
        project,
        why=body.why,
        rq=body.rq,
        plan=body.plan,
        hyp=body.hyp,
        validation=body.validation,
        falsify=body.falsify,
        amend=body.amend,
        reason=body.reason,
    )
    db.commit()
    return project_detail(owned_project(db, user, project_id))


@app.post("/api/projects/{project_id}/question/lock")
def post_lock_question(
    project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    project = owned_project(db, user, project_id)
    lock_question(project)
    db.commit()
    return project_detail(owned_project(db, user, project_id))


# ---------- papers (nested) ----------


def _grokbot_rate(request: Request, user: User) -> None:
    bearer = request.headers.get("authorization", "")
    key = hashlib.sha256(bearer.encode()).hexdigest() if bearer else f"user:{user.id}"
    try:
        check_rate_limit(key)
    except GrokbotWriteError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error


def _evidence_dicts(items: list[GrokbotEvidenceItem] | None) -> list[dict] | None:
    if items is None:
        return None
    return [item.model_dump() for item in items]


@app.get("/api/grokbot/v1/projects")
def grokbot_list_projects(
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    _grokbot_rate(request, user)
    projects = list(
        db.scalars(
            select(Project)
            .where(Project.user_id == user.id)
            .options(selectinload(Project.papers).selectinload(Paper.claims))
            .order_by(Project.updated_at.desc(), Project.id.desc())
        )
    )
    return [project_summary(project) for project in projects]


@app.get("/api/grokbot/v1/projects/{project_id}/papers")
def grokbot_list_project_papers(
    project_id: int,
    request: Request,
    fields: str | None = None,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    project = grokbot_owned_project(db, user, project_id)
    papers = project_papers(db, project)
    if fields == "summary":
        return {
            "project": project_detail(project),
            "papers": [paper_summary(paper) for paper in papers],
        }
    return {
        "project": project_detail(project),
        "papers": [paper_detail(paper) for paper in papers],
    }


@app.get("/api/grokbot/v1/projects/{project_id}/papers/{paper_id}")
def grokbot_get_paper(
    project_id: int,
    paper_id: int,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    return paper_detail(grokbot_owned_paper(db, user, project_id, paper_id))


@app.patch("/api/grokbot/v1/projects/{project_id}/papers/{paper_id}/metadata")
def grokbot_update_paper_metadata(
    project_id: int,
    paper_id: int,
    body: PaperYearUpdateRequest,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    paper = grokbot_owned_paper(db, user, project_id, paper_id)
    before_year = paper.year
    paper.year = body.year.strip()
    record_audit(
        db,
        user=user,
        project_id=project_id,
        entity_type="paper",
        entity_id=paper.id,
        action="paper_year_updated",
        actor="grokbot",
        before={"year": before_year},
        after={"year": paper.year},
    )
    db.commit()
    return paper_summary(paper)


@app.get("/api/grokbot/v1/projects/{project_id}/audit/progress")
def grokbot_audit_progress(
    project_id: int,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    project = grokbot_owned_project(db, user, project_id)
    progress = grokbot_audit_progress_counts(project_papers(db, project))
    progress["relevance_rescore"] = rescore_queue.status(project_id, db)
    return progress


@app.post("/api/grokbot/v1/projects/{project_id}/papers")
def grokbot_upload_paper(
    project_id: int,
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    project = grokbot_owned_project(db, user, project_id)
    result = extract_and_save_pdf(db, user, project, file)
    record_audit(
        db,
        user=user,
        project_id=project_id,
        entity_type="paper",
        entity_id=result["id"],
        action="paper_uploaded",
        actor="grokbot",
        after={"title": result["title"], "filename": result["filename"]},
    )
    db.commit()
    return result


@app.patch("/api/grokbot/v1/projects/{project_id}/papers/{paper_id}/claims/{claim_id}/audit")
@app.patch("/api/grokbot/v1/projects/{project_id}/papers/{paper_id}/claims/{claim_id}/ai-review")
def grokbot_claim_audit(
    project_id: int,
    paper_id: int,
    claim_id: int,
    body: GrokbotClaimAuditBody,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    paper = grokbot_owned_paper(db, user, project_id, paper_id)
    claim = next((c for c in paper.claims if c.id == claim_id), None)
    if claim is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    batch_id = new_batch_id()
    before = claim.ai_review
    try:
        apply_claim_audit(
            claim,
            paper,
            verdict=body.verdict,
            confidence=body.confidence,
            confidence_reason=body.confidence_reason,
            evidence=_evidence_dicts(body.evidence),
            signals=body.signals,
            note=body.note,
            suggested_fix=body.suggested_fix,
            suggested_text=body.suggested_text,
            column_flag=body.column_flag,
            batch_id=batch_id,
        )
    except GrokbotWriteError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    record_audit(
        db,
        user=user,
        project_id=project_id,
        entity_type="claim",
        entity_id=claim.id,
        action="ai_review_suggested",
        actor="grokbot",
        before=before,
        after=claim.ai_review,
        batch_id=batch_id,
    )
    db.commit()
    paper = owned_paper(db, user, project_id, paper_id)
    claim = next(c for c in paper.claims if c.id == claim_id)
    return claim_to_dict(claim)


@app.post("/api/grokbot/v1/projects/{project_id}/claims/bulk-audit")
@app.post("/api/grokbot/v1/projects/{project_id}/claims/ai-review/bulk")
def grokbot_bulk_claim_audit(
    project_id: int,
    body: GrokbotBulkClaimAuditBody,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    if len(body.items) > BULK_MAX_ITEMS:
        raise HTTPException(status_code=422, detail=f"Bulk max is {BULK_MAX_ITEMS} items")
    grokbot_owned_project(db, user, project_id)
    batch_id = new_batch_id()
    updated = 0
    errors: list[dict] = []
    for item in body.items:
        try:
            paper = grokbot_owned_paper(db, user, project_id, item.paper_id)
            claim = next((c for c in paper.claims if c.id == item.claim_id), None)
            if claim is None:
                raise GrokbotWriteError("Claim not found", status_code=404)
            before = claim.ai_review
            apply_claim_audit(
                claim,
                paper,
                verdict=item.verdict,
                confidence=item.confidence,
                confidence_reason=item.confidence_reason,
                evidence=_evidence_dicts(item.evidence),
                signals=item.signals,
                note=item.note,
                suggested_fix=item.suggested_fix,
                suggested_text=item.suggested_text,
                column_flag=item.column_flag,
                batch_id=batch_id,
            )
            record_audit(
                db,
                user=user,
                project_id=project_id,
                entity_type="claim",
                entity_id=claim.id,
                action="ai_review_suggested",
                actor="grokbot",
                before=before,
                after=claim.ai_review,
                batch_id=batch_id,
            )
            updated += 1
        except HTTPException as error:
            errors.append({"claim_id": item.claim_id, "detail": error.detail})
        except GrokbotWriteError as error:
            errors.append({"claim_id": item.claim_id, "detail": error.detail})
    db.commit()
    return {"batch_id": batch_id, "updated": updated, "errors": errors}


@app.post("/api/grokbot/v1/projects/{project_id}/claims/bulk-audit/undo")
@app.post("/api/grokbot/v1/projects/{project_id}/claims/ai-review/bulk/undo")
def grokbot_bulk_claim_audit_undo(
    project_id: int,
    body: GrokbotBatchUndoBody,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    project = grokbot_owned_project(db, user, project_id)
    cleared = 0
    for paper in project_papers(db, project):
        for claim in paper.claims:
            before = claim.ai_review
            if clear_claim_grokbot_suggestion(claim, batch_id=body.batch_id):
                record_audit(
                    db,
                    user=user,
                    project_id=project_id,
                    entity_type="claim",
                    entity_id=claim.id,
                    action="ai_review_undone",
                    actor="grokbot",
                    before=before,
                    after=None,
                    batch_id=body.batch_id,
                )
                cleared += 1
    db.commit()
    return {"batch_id": body.batch_id, "cleared": cleared}


@app.put("/api/grokbot/v1/projects/{project_id}/papers/{paper_id}/screening-suggestion")
def grokbot_put_screening_suggestion(
    project_id: int,
    paper_id: int,
    body: GrokbotScreeningSuggestionBody,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    paper = grokbot_owned_paper(db, user, project_id, paper_id)
    batch_id = new_batch_id()
    before = dict(paper.screening or {})
    try:
        suggestion = apply_screening_suggestion(
            paper,
            decision=body.decision,
            relevance=body.relevance,
            confidence=body.confidence,
            reason=body.reason,
            evidence=_evidence_dicts(body.evidence),
            batch_id=batch_id,
        )
    except GrokbotWriteError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    record_audit(
        db,
        user=user,
        project_id=project_id,
        entity_type="paper_screening",
        entity_id=paper.id,
        action="screening_suggestion",
        actor="grokbot",
        before=before,
        after=paper.screening,
        batch_id=batch_id,
    )
    db.commit()
    return {"screening": normalize_screening(paper.screening), "ai_suggestion": suggestion}


@app.delete("/api/grokbot/v1/projects/{project_id}/papers/{paper_id}/screening-suggestion")
def grokbot_delete_screening_suggestion(
    project_id: int,
    paper_id: int,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    paper = grokbot_owned_paper(db, user, project_id, paper_id)
    before = dict(paper.screening or {})
    cleared = clear_screening_suggestion(paper)
    if cleared:
        record_audit(
            db, user=user, project_id=project_id, entity_type="paper_screening",
            entity_id=paper.id, action="screening_suggestion_undone", actor="grokbot",
            before=before, after=paper.screening,
        )
    db.commit()
    return {"screening": normalize_screening(paper.screening)}


@app.post("/api/grokbot/v1/projects/{project_id}/screening-suggestion/bulk")
def grokbot_bulk_screening_suggestion(
    project_id: int,
    body: GrokbotBulkScreeningBody,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    if len(body.items) > BULK_MAX_ITEMS:
        raise HTTPException(status_code=422, detail=f"Bulk max is {BULK_MAX_ITEMS} items")
    grokbot_owned_project(db, user, project_id)
    batch_id = new_batch_id()
    updated = 0
    errors: list[dict] = []
    for item in body.items:
        try:
            paper = grokbot_owned_paper(db, user, project_id, item.paper_id)
            before = dict(paper.screening or {})
            apply_screening_suggestion(
                paper,
                decision=item.decision,
                relevance=item.relevance,
                confidence=item.confidence,
                reason=item.reason,
                evidence=_evidence_dicts(item.evidence),
                batch_id=batch_id,
            )
            record_audit(
                db, user=user, project_id=project_id, entity_type="paper_screening",
                entity_id=paper.id, action="screening_suggestion", actor="grokbot",
                before=before, after=paper.screening, batch_id=batch_id,
            )
            updated += 1
        except HTTPException as error:
            errors.append({"paper_id": item.paper_id, "detail": error.detail})
        except GrokbotWriteError as error:
            errors.append({"paper_id": item.paper_id, "detail": error.detail})
    db.commit()
    return {"batch_id": batch_id, "updated": updated, "errors": errors}


@app.post("/api/grokbot/v1/projects/{project_id}/screening-suggestion/bulk/undo")
def grokbot_bulk_screening_undo(
    project_id: int,
    body: GrokbotBatchUndoBody,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    project = grokbot_owned_project(db, user, project_id)
    cleared = 0
    for paper in project_papers(db, project):
        before = dict(paper.screening or {})
        if clear_screening_suggestion(paper, batch_id=body.batch_id):
            record_audit(
                db, user=user, project_id=project_id, entity_type="paper_screening",
                entity_id=paper.id, action="screening_suggestion_undone", actor="grokbot",
                before=before, after=paper.screening, batch_id=body.batch_id,
            )
            cleared += 1
    db.commit()
    return {"batch_id": body.batch_id, "cleared": cleared}


@app.put("/api/grokbot/v1/projects/{project_id}/rankings")
def grokbot_put_rankings(
    project_id: int,
    body: GrokbotRankingsUpdateBody,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    grokbot_owned_project(db, user, project_id)
    return _apply_rankings(db, user, project_id, body)


@app.get("/api/grokbot/v1/projects/{project_id}/completeness-checklist")
def grokbot_get_completeness_checklist(
    project_id: int,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    project = grokbot_owned_project(db, user, project_id)
    return {"completeness_checklist": completeness_checklist_for(project)}


@app.post("/api/grokbot/v1/projects/{project_id}/papers/{paper_id}/claim-suggestions")
def grokbot_create_claim_suggestions(
    project_id: int,
    paper_id: int,
    body: GrokbotClaimSuggestionsBody,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    if len(body.items) > BULK_MAX_ITEMS:
        raise HTTPException(status_code=422, detail=f"Bulk max is {BULK_MAX_ITEMS} items")
    paper = grokbot_owned_paper(db, user, project_id, paper_id)
    batch_id = new_batch_id()
    pdf_bytes = pdf_storage.read_pdf(paper.id) if pdf_storage.has_pdf(paper.id) else None
    created, errors = create_claim_suggestions(
        paper,
        [item.model_dump() for item in body.items],
        batch_id=batch_id,
        pdf_bytes=pdf_bytes,
    )
    if errors:
        db.rollback()
        raise HTTPException(status_code=422, detail={"errors": errors})
    for claim in paper.claims:
        suggestion = claim.ai_suggestion if isinstance(claim.ai_suggestion, dict) else {}
        if claim.origin == ORIGIN_GROKBOT_SUGGESTION and suggestion.get("batch_id") == batch_id:
            db.flush()
            record_audit(
                db, user=user, project_id=project_id, entity_type="claim",
                entity_id=claim.id, action="claim_suggestion_created", actor="grokbot",
                before=None, after=claim.ai_suggestion, batch_id=batch_id,
            )
    db.commit()
    return {"batch_id": batch_id, "created": created, "errors": errors}


@app.post("/api/grokbot/v1/projects/{project_id}/papers/{paper_id}/claim-suggestions/undo")
def grokbot_undo_claim_suggestions(
    project_id: int,
    paper_id: int,
    body: GrokbotBatchUndoBody,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    paper = grokbot_owned_paper(db, user, project_id, paper_id)
    grokbot_owned_project(db, user, project_id)
    removed = undo_claim_suggestions(paper, body.batch_id)
    for claim in removed:
        claim_id = claim.id
        suggestion = claim.ai_suggestion
        record_audit(
            db, user=user, project_id=project_id, entity_type="claim",
            entity_id=claim_id, action="claim_suggestion_undone", actor="grokbot",
            before=suggestion, after=None, batch_id=body.batch_id,
        )
        db.delete(claim)
    db.commit()
    return {"batch_id": body.batch_id, "cleared": len(removed)}


@app.post("/api/grokbot/v1/projects/{project_id}/claim-suggestions/undo")
def grokbot_undo_project_claim_suggestions(
    project_id: int,
    body: GrokbotBatchUndoBody,
    request: Request,
    user: User = Depends(grokbot_user),
    db: Session = Depends(get_db),
) -> dict:
    _grokbot_rate(request, user)
    project = grokbot_owned_project(db, user, project_id)
    removed_count = 0
    for paper in project_papers(db, project):
        removed = undo_claim_suggestions(paper, body.batch_id)
        for claim in removed:
            claim_id = claim.id
            record_audit(
                db,
                user=user,
                project_id=project_id,
                entity_type="claim",
                entity_id=claim_id,
                action="claim_suggestion_undone",
                actor="grokbot",
                before=claim.ai_suggestion,
                after=None,
                batch_id=body.batch_id,
            )
            db.delete(claim)
            removed_count += 1
    db.commit()
    return {"batch_id": body.batch_id, "cleared": removed_count}


@app.get("/api/projects/{project_id}/papers")
def list_papers(project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    project = owned_project(db, user, project_id)
    return [paper_summary(paper) for paper in project_papers(db, project)]


@app.post("/api/projects/{project_id}/papers")
def upload_paper(
    project_id: int,
    file: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    project = owned_project(db, user, project_id)
    return extract_and_save_pdf(db, user, project, file)


@app.post("/api/projects/{project_id}/papers/sample")
def add_sample_paper(
    project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    project = owned_project(db, user, project_id)
    paper = save_paper(
        db, user, project, sample.SAMPLE_FILENAME, sample.SAMPLE_PARAGRAPHS, sample.SAMPLE_EXTRACTION
    )
    return paper_detail(paper)


@app.get("/api/projects/{project_id}/papers/{paper_id}")
def get_paper(
    project_id: int, paper_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    paper = owned_paper(db, user, project_id, paper_id)
    if pdf_storage.has_pdf(paper.id):
        apply_highlight_rects(paper, pdf_storage.read_pdf(paper.id))
        db.commit()
        paper = owned_paper(db, user, project_id, paper_id)
    return paper_detail(paper)


@app.patch("/api/projects/{project_id}/papers/{paper_id}/metadata")
def update_paper_metadata(
    project_id: int,
    paper_id: int,
    body: PaperYearUpdateRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper = owned_paper(db, user, project_id, paper_id)
    before_year = paper.year
    paper.year = body.year.strip()
    record_audit(
        db,
        user=user,
        project_id=project_id,
        entity_type="paper",
        entity_id=paper.id,
        action="paper_year_updated",
        actor="human",
        before={"year": before_year},
        after={"year": paper.year},
    )
    db.commit()
    return paper_summary(paper)


@app.post("/api/projects/{project_id}/papers/{paper_id}/completeness-review")
def completeness_review(
    project_id: int,
    paper_id: int,
    body: CompletenessReviewRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    project = owned_project(db, user, project_id)
    paper = owned_paper(db, user, project_id, paper_id)
    summaries = dict(body.summaries) if body.summaries is not None else merged_column_summaries(paper)
    for column in COLUMN_NAMES:
        if not (summaries.get(column) or "").strip():
            raise HTTPException(
                status_code=422,
                detail=f"Fill in the {column} column summary before running a completeness review.",
            )
    pending = [claim for claim in paper.claims if not claim.verdict]
    if pending:
        raise HTTPException(
            status_code=422,
            detail="Audit all current notes first (every note needs Correct, Wrong, or Unsure).",
        )

    paragraphs = [
        ParsedParagraph(page_number=paragraph.page_number, text=paragraph.text)
        for paragraph in paper.paragraphs
    ]
    try:
        review = gap_review.run_completeness_review(
            paragraphs,
            compose_project_prompt(project),
            paper,
            summaries,
            system_prompt=system_prompt_for(user.ai_prompts, "completeness_review"),
        )
    except extract.ExtractionError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error

    added_ids: list[int] = []
    if body.add_suggestions and review.additional_claims:
        paragraph_texts = [paragraph.text for paragraph in paper.paragraphs]
        next_position = max((claim.position for claim in paper.claims), default=-1) + 1
        pdf_bytes = pdf_storage.read_pdf(paper.id) if pdf_storage.has_pdf(paper.id) else None
        for offset, extracted in enumerate(review.additional_claims):
            if extracted.kind == "draft":
                continue
            claim = claim_from_extracted(
                extracted,
                position=next_position + offset,
                paragraph_texts=paragraph_texts,
                origin="gap_review",
            )
            paper.claims.append(claim)
            db.flush()
            if pdf_bytes:
                reverify_claim(claim, paper, pdf_bytes)
            else:
                apply_quote_support([claim])
            added_ids.append(claim.id)
            record_audit(
                db,
                user=user,
                project_id=project_id,
                entity_type="claim",
                entity_id=claim.id,
                action="claim_suggested",
                actor="deepseek",
                after=claim_to_dict(claim),
            )
        db.commit()

    paper = owned_paper(db, user, project_id, paper_id)
    return {
        "review": review.model_dump(),
        "added_claim_ids": added_ids,
        "paper": paper_detail(paper),
    }


@app.post("/api/projects/{project_id}/papers/{paper_id}/screening/suggest")
def suggest_paper_screening(
    project_id: int,
    paper_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    project = owned_project(db, user, project_id)
    paper = owned_paper(db, user, project_id, paper_id)
    screening_before = dict(paper.screening or {})
    paragraphs = [
        ParsedParagraph(page_number=paragraph.page_number, text=paragraph.text)
        for paragraph in paper.paragraphs
    ]
    if not paragraphs:
        raise HTTPException(status_code=422, detail="This paper has no text to analyze.")
    try:
        suggestion = screening_extract.run_screening_suggestion(
            paragraphs,
            compose_project_prompt(project),
            system_prompt=system_prompt_for(user.ai_prompts, "screening"),
        )
    except extract.ExtractionError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    paper.screening = screening_extract.screening_from_ai(
        suggestion,
        paper.screening,
        previous_scored_at=paper.created_at.isoformat() + "Z",
        preserve_manual_relevance=has_human_screening_edit(
            db, paper.id, "relevance", normalize_screening(paper.screening)["relevance"]
        ),
        preserve_manual_reason=has_human_screening_edit(
            db,
            paper.id,
            "relevance_reason",
            normalize_screening(paper.screening)["relevance_reason"],
        ),
    )
    sync_so_what_from_relevance_reason(paper)
    record_audit(
        db,
        user=user,
        project_id=project_id,
        entity_type="paper_screening",
        entity_id=paper.id,
        action="screening_suggested",
        actor="deepseek",
        before=screening_before,
        after=paper.screening,
    )
    db.commit()
    return paper_summary(owned_paper(db, user, project_id, paper_id))


@app.patch("/api/projects/{project_id}/papers/{paper_id}/screening")
def update_paper_screening(
    project_id: int,
    paper_id: int,
    body: PaperScreeningUpdateRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper = owned_paper(db, user, project_id, paper_id)
    before = dict(paper.screening or {})
    patch = body.model_dump(exclude_unset=True)
    paper.screening = merge_screening_update(paper.screening, patch)
    if "decision" in patch and patch["decision"] is not None:
        raw = dict(paper.screening or {})
        suggestion = raw.get("ai_suggestion")
        if isinstance(suggestion, dict) and suggestion.get("status", "pending") == "pending":
            raw["ai_suggestion"] = {
                **suggestion,
                "status": "rejected",
                "rejected_at": utc_iso_now(),
            }
            paper.screening = raw
    if "relevance_reason" in patch:
        sync_so_what_from_relevance_reason(paper)
    record_audit(
        db, user=user, project_id=project_id, entity_type="paper_screening",
        entity_id=paper.id, action="screening_edited", actor="human",
        before=before, after=paper.screening,
        batch_id=(before.get("ai_suggestion") or {}).get("batch_id")
        if isinstance(before.get("ai_suggestion"), dict)
        else None,
    )
    db.commit()
    return paper_summary(owned_paper(db, user, project_id, paper_id))


@app.get("/api/projects/{project_id}/relevance/rescore-status")
def relevance_rescore_status(
    project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    owned_project(db, user, project_id)
    return rescore_queue.status(project_id, db)


@app.post("/api/projects/{project_id}/relevance/rescore")
def start_relevance_rescore(
    project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    owned_project(db, user, project_id)
    rescore_queue.start(project_id, db)
    return rescore_queue.status(project_id, db)


@app.put("/api/projects/{project_id}/papers/{paper_id}/summaries")
def update_column_summaries(
    project_id: int,
    paper_id: int,
    body: ColumnSummariesRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper = owned_paper(db, user, project_id, paper_id)
    updated = dict(paper.column_summaries or {})
    for column in COLUMN_NAMES:
        if column in body.summaries:
            updated[column] = body.summaries[column]
    paper.column_summaries = updated
    db.commit()
    return paper_detail(owned_paper(db, user, project_id, paper_id))


@app.delete("/api/projects/{project_id}/papers/{paper_id}")
def delete_paper(
    project_id: int, paper_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    paper = owned_paper(db, user, project_id, paper_id)
    pdf_storage.delete_pdf(paper_id)
    db.delete(paper)
    db.commit()
    return {"ok": True}


@app.get("/api/projects/{project_id}/papers/{paper_id}/file")
def get_paper_file(
    project_id: int, paper_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    owned_paper(db, user, project_id, paper_id)
    if not pdf_storage.has_pdf(paper_id):
        raise HTTPException(status_code=404, detail="No PDF stored for this paper")
    try:
        pdf_bytes = pdf_storage.read_pdf(paper_id)
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail="No PDF stored for this paper") from error
    return Response(content=pdf_bytes, media_type="application/pdf")


@app.post("/api/projects/{project_id}/papers/{paper_id}/file")
def attach_paper_file(
    project_id: int,
    paper_id: int,
    file: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper = owned_paper(db, user, project_id, paper_id)
    pdf_bytes = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(pdf_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="PDF is larger than 50 MB")
    try:
        parse_pdf(pdf_bytes)
    except PdfParseError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    apply_highlight_rects(paper, pdf_bytes)
    verified = [
        claim
        for claim in paper.claims
        if claim.verification_status in ("verified", "verified_loose") and claim.quote
    ]
    if verified and not any(claim.highlight_rects for claim in verified):
        raise HTTPException(
            status_code=422,
            detail="None of the verified quotes were found in this PDF. Check that it matches the uploaded paper.",
        )

    pdf_storage.save_pdf(paper.id, pdf_bytes)
    db.commit()
    return paper_detail(owned_paper(db, user, project_id, paper_id))


@app.post("/api/projects/{project_id}/papers/{paper_id}/columns/{column_name}/refresh-claims")
def refresh_column_claims(
    project_id: int,
    paper_id: int,
    column_name: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    column = unquote(column_name)
    if column not in COLUMN_NAMES:
        raise HTTPException(status_code=422, detail=f"column must be one of {COLUMN_NAMES}")
    project = owned_project(db, user, project_id)
    paper = owned_paper(db, user, project_id, paper_id)
    paragraphs = [
        ParsedParagraph(page_number=paragraph.page_number, text=paragraph.text)
        for paragraph in paper.paragraphs
    ]
    if not paragraphs:
        raise HTTPException(status_code=422, detail="This paper has no text to analyze.")
    try:
        refresh = column_extract.run_column_refresh(
            paragraphs,
            compose_project_prompt(project),
            column,
            list(paper.claims),
            prompt_overrides=user.ai_prompts,
        )
    except extract.ExtractionError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error

    column_claim_ids = {claim.id for claim in paper.claims if claim.column_name == column}
    drop_ids = {
        review.id
        for review in refresh.reviews
        if review.action == "drop" and review.id in column_claim_ids
    }
    for claim in list(paper.claims):
        if claim.column_name != column or claim.verdict is not None:
            continue
        if claim.id in drop_ids:
            paper.claims.remove(claim)
            db.delete(claim)
    db.flush()

    def norm_text(text: str | None) -> str:
        return (text or "").strip().lower()

    kept_texts = {
        norm_text(claim.text) for claim in paper.claims if claim.column_name == column
    }
    still_has_draft = any(
        claim.column_name == column and claim.kind == "draft" for claim in paper.claims
    )
    to_add = list(refresh.claims)
    if column == "So what" and still_has_draft:
        to_add = [item for item in to_add if item.kind != "draft"]

    paragraph_texts = [paragraph.text for paragraph in paper.paragraphs]
    next_position = max((claim.position for claim in paper.claims), default=-1) + 1
    pdf_bytes = pdf_storage.read_pdf(paper.id) if pdf_storage.has_pdf(paper.id) else None
    add_offset = 0
    for item in to_add:
        if norm_text(item.text) in kept_texts:
            continue
        kept_texts.add(norm_text(item.text))
        claim = claim_from_extracted(
            item,
            position=next_position + add_offset,
            paragraph_texts=paragraph_texts,
            origin="column_refresh",
        )
        add_offset += 1
        paper.claims.append(claim)
        db.flush()
        if pdf_bytes:
            reverify_claim(claim, paper, pdf_bytes)
        else:
            apply_quote_support([claim])
        record_audit(
            db,
            user=user,
            project_id=project_id,
            entity_type="claim",
            entity_id=claim.id,
            action="claim_refreshed",
            actor="deepseek",
            after=claim_to_dict(claim),
        )
    if column == "So what":
        sync_so_what_from_relevance_reason(paper)
        if not (normalize_screening(paper.screening).get("relevance_reason") or "").strip():
            sync_relevance_reason_from_so_what(paper)
    db.commit()
    paper = owned_paper(db, user, project_id, paper_id)
    if pdf_bytes:
        apply_highlight_rects(paper, pdf_bytes)
        db.commit()
        paper = owned_paper(db, user, project_id, paper_id)
    return paper_detail(paper)


@app.put("/api/projects/{project_id}/papers/{paper_id}/claims/{claim_id}")
def update_claim(
    project_id: int,
    paper_id: int,
    claim_id: int,
    body: ClaimUpdateRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper = owned_paper(db, user, project_id, paper_id)
    claim = next((claim for claim in paper.claims if claim.id == claim_id), None)
    if claim is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    before = {
        "verdict": claim.verdict,
        "verdict_source": claim.verdict_source,
        "text": claim.text,
        "quote": claim.quote,
        "ai_review": claim.ai_review,
    }
    edited = False
    if body.verdict is not None:
        if body.verdict not in VERDICTS:
            raise HTTPException(status_code=422, detail=f"verdict must be one of {VERDICTS}")
        claim.verdict = body.verdict
        claim.verdict_source = "human"
        edited = True
    if body.text is not None:
        if claim.kind not in ("draft", "extract", "inference"):
            raise HTTPException(status_code=422, detail="This claim type cannot be edited")
        preserve_ai_original_if_needed(claim, body.text, body.quote)
        claim.text = body.text
        edited = True
        if claim.kind == "draft" and claim.column_name == "So what":
            sync_relevance_reason_from_so_what(paper)
    if body.quote is not None:
        if claim.kind not in ("extract", "inference"):
            raise HTTPException(status_code=422, detail="Only extract or inference claims can have a quote")
        preserve_ai_original_if_needed(claim, body.text, body.quote)
        claim.quote = body.quote or None
        edited = True

    if edited and is_pending_claim_suggestion(claim):
        accept_new_claim_suggestion(claim)
    if edited and isinstance(claim.ai_review, dict) and claim.ai_review.get("status") == "pending":
        claim.ai_review = {**claim.ai_review, "status": "edited", "edited_at": utc_iso_now()}

    should_reverify = body.reverify or body.quote is not None
    if should_reverify and claim.kind in ("extract", "inference"):
        pdf_bytes = pdf_storage.read_pdf(paper.id) if pdf_storage.has_pdf(paper.id) else None
        reverify_claim(claim, paper, pdf_bytes)

    if edited:
        record_audit(
            db, user=user, project_id=project_id, entity_type="claim",
            entity_id=claim.id, action="claim_edited", actor="human",
            before=before,
            after={
                "verdict": claim.verdict,
                "verdict_source": claim.verdict_source,
                "text": claim.text,
                "quote": claim.quote,
                "ai_review": claim.ai_review,
            },
            batch_id=(claim.ai_review or {}).get("batch_id") if isinstance(claim.ai_review, dict) else None,
        )
    db.commit()
    return claim_to_dict(claim)


@app.delete("/api/projects/{project_id}/papers/{paper_id}/claims/{claim_id}")
def delete_wrong_claim(
    project_id: int,
    paper_id: int,
    claim_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper = owned_paper(db, user, project_id, paper_id)
    claim = next((claim for claim in paper.claims if claim.id == claim_id), None)
    if claim is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    if claim.verdict != "wrong":
        raise HTTPException(status_code=409, detail="Only claims marked Wrong can be deleted here")

    before = claim_to_dict(claim)
    record_audit(
        db,
        user=user,
        project_id=project_id,
        entity_type="claim",
        entity_id=claim.id,
        action="wrong_claim_deleted",
        actor="human",
        before=before,
    )
    paper.claims.remove(claim)
    db.delete(claim)
    db.commit()
    return {"deleted": True, "claim_id": claim_id, "paper": paper_summary(paper)}


@app.post("/api/projects/{project_id}/claims/{claim_id}/ai-suggestion/accept")
@app.post("/api/projects/{project_id}/claims/{claim_id}/ai-review/accept")
def accept_claim_ai_suggestion(
    project_id: int,
    claim_id: int,
    body: ClaimAiAcceptBody = ClaimAiAcceptBody(),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _paper, claim = owned_claim(db, user, project_id, claim_id)
    before = claim.ai_review if isinstance(claim.ai_review, dict) else claim.ai_suggestion
    try:
        if is_pending_claim_suggestion(claim):
            accept_new_claim_suggestion(claim)
        elif isinstance(claim.ai_review, dict) and claim.ai_review.get("status") == "pending":
            accept_claim_review(claim, verdict=body.verdict)
        else:
            accept_claim_suggestion(
                claim, verdict=body.verdict, apply_suggested_text=body.apply_suggested_text
            )
    except GrokbotWriteError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    record_audit(
        db, user=user, project_id=project_id, entity_type="claim",
        entity_id=claim.id, action="ai_review_accepted", actor="human",
        before=before,
        after=claim.ai_review if isinstance(claim.ai_review, dict) else claim.ai_suggestion,
        batch_id=(claim.ai_review or claim.ai_suggestion or {}).get("batch_id"),
    )
    db.commit()
    return claim_to_dict(claim)


@app.post("/api/projects/{project_id}/claims/{claim_id}/ai-suggestion/reject")
@app.post("/api/projects/{project_id}/claims/{claim_id}/ai-review/reject")
def reject_claim_ai_suggestion(
    project_id: int,
    claim_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper, claim = owned_claim(db, user, project_id, claim_id)
    before = claim.ai_review if isinstance(claim.ai_review, dict) else claim.ai_suggestion
    try:
        if is_pending_claim_suggestion(claim):
            deleted = reject_new_claim_suggestion(paper, claim)
            claim_id_deleted = deleted.id
            record_audit(
                db,
                user=user,
                project_id=project_id,
                entity_type="claim",
                entity_id=claim_id_deleted,
                action="claim_suggestion_rejected",
                actor="human",
                before=before,
                after={"status": "rejected"},
                batch_id=(before or {}).get("batch_id") if isinstance(before, dict) else None,
            )
            db.delete(deleted)
            db.commit()
            return {"deleted": True, "id": claim_id_deleted}
        if isinstance(claim.ai_review, dict) and claim.ai_review.get("status") == "pending":
            reject_claim_review(claim)
        else:
            reject_claim_suggestion(claim)
    except GrokbotWriteError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    record_audit(
        db, user=user, project_id=project_id, entity_type="claim",
        entity_id=claim.id, action="ai_review_rejected", actor="human",
        before=before,
        after=claim.ai_review if isinstance(claim.ai_review, dict) else claim.ai_suggestion,
        batch_id=(claim.ai_review or claim.ai_suggestion or {}).get("batch_id"),
    )
    db.commit()
    return claim_to_dict(claim)


@app.post("/api/projects/{project_id}/claims/{claim_id}/ai-review/edit")
def edit_claim_ai_review(
    project_id: int,
    claim_id: int,
    body: ClaimAiReviewEditBody,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper, claim = owned_claim(db, user, project_id, claim_id)
    if body.text is None and body.quote is None and body.verdict is None:
        raise HTTPException(status_code=422, detail="Provide at least one edited field.")
    before = {
        "text": claim.text,
        "quote": claim.quote,
        "verdict": claim.verdict,
        "verdict_source": claim.verdict_source,
        "ai_review": claim.ai_review,
    }
    try:
        edit_claim_review(claim, text=body.text, quote=body.quote, verdict=body.verdict)
    except GrokbotWriteError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    if body.quote is not None and claim.kind in ("extract", "inference"):
        pdf_bytes = pdf_storage.read_pdf(paper.id) if pdf_storage.has_pdf(paper.id) else None
        reverify_claim(claim, paper, pdf_bytes)
    record_audit(
        db, user=user, project_id=project_id, entity_type="claim",
        entity_id=claim.id, action="ai_review_edited", actor="human",
        before=before,
        after={
            "text": claim.text,
            "quote": claim.quote,
            "verdict": claim.verdict,
            "verdict_source": claim.verdict_source,
            "ai_review": claim.ai_review,
        },
        batch_id=(claim.ai_review or {}).get("batch_id"),
    )
    db.commit()
    return claim_to_dict(claim)


@app.put("/api/projects/{project_id}/completeness-checklist")
def put_project_completeness_checklist(
    project_id: int,
    body: CompletenessChecklistUpdateBody,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    project = owned_project(db, user, project_id)
    try:
        checklist = set_project_completeness_checklist(project, body.completeness_checklist)
    except GrokbotWriteError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    db.commit()
    return {"completeness_checklist": checklist}


@app.post("/api/projects/{project_id}/papers/{paper_id}/screening-suggestion/accept")
def accept_paper_screening_suggestion(
    project_id: int,
    paper_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper = owned_paper(db, user, project_id, paper_id)
    before = dict(paper.screening or {})
    try:
        accept_screening_suggestion(paper)
    except GrokbotWriteError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    record_audit(
        db, user=user, project_id=project_id, entity_type="paper_screening",
        entity_id=paper.id, action="screening_suggestion_accepted", actor="human",
        before=before, after=paper.screening,
        batch_id=(before.get("ai_suggestion") or {}).get("batch_id")
        if isinstance(before.get("ai_suggestion"), dict)
        else None,
    )
    db.commit()
    return paper_summary(owned_paper(db, user, project_id, paper_id))


@app.post("/api/projects/{project_id}/papers/{paper_id}/screening-suggestion/reject")
def reject_paper_screening_suggestion(
    project_id: int,
    paper_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper = owned_paper(db, user, project_id, paper_id)
    before = dict(paper.screening or {})
    try:
        reject_screening_suggestion(paper)
    except GrokbotWriteError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    record_audit(
        db, user=user, project_id=project_id, entity_type="paper_screening",
        entity_id=paper.id, action="screening_suggestion_rejected", actor="human",
        before=before, after=paper.screening,
        batch_id=(before.get("ai_suggestion") or {}).get("batch_id")
        if isinstance(before.get("ai_suggestion"), dict)
        else None,
    )
    db.commit()
    return paper_summary(owned_paper(db, user, project_id, paper_id))


@app.put("/api/projects/{project_id}/rankings")
def put_project_rankings(
    project_id: int,
    body: RankingsUpdateBody,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    return _apply_rankings(db, user, project_id, body)


# ---------- project audit queue & bulk accept ----------


@app.get("/api/projects/{project_id}/audit/queue")
def audit_queue(
    project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    project = owned_project(db, user, project_id)
    papers = [p for p in project_papers(db, project) if not is_discarded(p.screening)]
    items = [
        queue_item_dict(paper, claim, risk.score, risk.reasons)
        for paper, claim, risk in unaudited_claims(papers)
    ]
    return {"items": items, "count": len(items)}


@app.get("/api/projects/{project_id}/audit/progress")
def audit_progress(
    project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    project = owned_project(db, user, project_id)
    papers = [p for p in project_papers(db, project) if not is_discarded(p.screening)]
    return overall_progress(papers)


@app.get("/api/projects/{project_id}/audit/bulk-accept/preview")
def bulk_accept_preview(
    project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    project = owned_project(db, user, project_id)
    papers = [p for p in project_papers(db, project) if not is_discarded(p.screening)]
    candidates = low_risk_candidates(papers)
    return {
        "criteria": {
            "kind": "extract",
            "verification_status": ["verified", "verified_loose"],
            "quote_support": "supported",
            "number_warnings": "empty",
            "verdict": None,
        },
        "count": len(candidates),
        "claims": [queue_item_dict(paper, claim, 0, ["low_risk"]) for paper, claim in candidates],
    }


@app.post("/api/projects/{project_id}/audit/bulk-accept")
def bulk_accept(
    project_id: int,
    body: BulkAcceptRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    if not body.claim_ids:
        raise HTTPException(status_code=422, detail="claim_ids must not be empty")
    project = owned_project(db, user, project_id)
    papers = [p for p in project_papers(db, project) if not is_discarded(p.screening)]
    by_id = {claim.id: (paper, claim) for paper in papers for claim in paper.claims}
    accepted: list[dict] = []
    skipped: list[dict] = []
    batch_id = new_batch_id()
    for claim_id in body.claim_ids:
        row = by_id.get(claim_id)
        if row is None:
            skipped.append({"id": claim_id, "reason": "not_found"})
            continue
        _paper, claim = row
        if not is_low_risk_for_bulk(claim):
            skipped.append({"id": claim_id, "reason": "not_low_risk"})
            continue
        before = {"verdict": claim.verdict, "verdict_source": claim.verdict_source}
        claim.verdict = "correct"
        claim.verdict_source = "bulk"
        record_audit(
            db,
            user=user,
            project_id=project_id,
            entity_type="claim",
            entity_id=claim.id,
            action="bulk_claim_accepted",
            actor="human",
            before=before,
            after={"verdict": claim.verdict, "verdict_source": claim.verdict_source},
            batch_id=batch_id,
        )
        accepted.append(claim_to_dict(claim))
    db.commit()
    papers = [p for p in project_papers(db, owned_project(db, user, project_id)) if not is_discarded(p.screening)]
    return {
        "accepted_count": len(accepted),
        "batch_id": batch_id,
        "skipped": skipped,
        "accepted": accepted,
        "progress": overall_progress(papers),
    }


@app.post("/api/projects/{project_id}/audit/bulk-accept/undo")
def bulk_accept_undo(
    project_id: int,
    body: BulkUndoRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    project = owned_project(db, user, project_id)
    papers = project_papers(db, project)
    bulk_claims = [
        claim for paper in papers for claim in paper.claims if claim.verdict_source == "bulk"
    ]
    if body.claim_ids is not None:
        wanted = set(body.claim_ids)
        bulk_claims = [claim for claim in bulk_claims if claim.id in wanted]
    undone_ids: list[int] = []
    batch_id = new_batch_id()
    for claim in bulk_claims:
        before = {"verdict": claim.verdict, "verdict_source": claim.verdict_source}
        claim.verdict = None
        claim.verdict_source = None
        record_audit(
            db,
            user=user,
            project_id=project_id,
            entity_type="claim",
            entity_id=claim.id,
            action="bulk_claim_accept_undone",
            actor="human",
            before=before,
            after={"verdict": None, "verdict_source": None},
            batch_id=batch_id,
        )
        undone_ids.append(claim.id)
    db.commit()
    papers = [p for p in project_papers(db, owned_project(db, user, project_id)) if not is_discarded(p.screening)]
    return {
        "undone_count": len(undone_ids),
        "undone_ids": undone_ids,
        "batch_id": batch_id,
        "progress": overall_progress(papers),
    }


@app.get("/api/projects/{project_id}/ai-reviews/bulk-accept/preview")
def bulk_ai_review_accept_preview(
    project_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    project = owned_project(db, user, project_id)
    candidates = []
    for paper in project_papers(db, project):
        if is_discarded(paper.screening):
            continue
        for claim in paper.claims:
            review = claim.ai_review if isinstance(claim.ai_review, dict) else {}
            signals = review.get("signals") if isinstance(review.get("signals"), dict) else {}
            if (
                review.get("status") == "pending"
                and review.get("confidence") == "high"
                and signals.get("quote_exact") is True
                and signals.get("numbers_found") is True
                and claim.verdict is None
            ):
                candidates.append(
                    {
                        **queue_item_dict(paper, claim, 0, ["ai_review"]),
                        "review_verdict": review.get("verdict"),
                        "confidence": review.get("confidence"),
                    }
                )
    return {
        "criteria": {
            "status": "pending",
            "confidence": "high",
            "quote_exact": True,
            "numbers_found": True,
        },
        "count": len(candidates),
        "claims": candidates,
    }


@app.post("/api/projects/{project_id}/ai-reviews/bulk-accept")
def bulk_ai_review_accept(
    project_id: int,
    body: BulkAiReviewAcceptBody,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    project = owned_project(db, user, project_id)
    by_id = {
        claim.id: (paper, claim)
        for paper in project_papers(db, project)
        if not is_discarded(paper.screening)
        for claim in paper.claims
    }
    batch_id = new_batch_id()
    accepted = []
    skipped = []
    for claim_id in dict.fromkeys(body.claim_ids):
        row = by_id.get(claim_id)
        if row is None:
            skipped.append({"id": claim_id, "reason": "not_found"})
            continue
        paper, claim = row
        review = claim.ai_review if isinstance(claim.ai_review, dict) else {}
        signals = review.get("signals") if isinstance(review.get("signals"), dict) else {}
        if not (
            review.get("status") == "pending"
            and review.get("confidence") == "high"
            and signals.get("quote_exact") is True
            and signals.get("numbers_found") is True
            and claim.verdict is None
        ):
            skipped.append({"id": claim_id, "reason": "criteria_not_met"})
            continue
        before = dict(review)
        try:
            accept_claim_review(claim)
        except GrokbotWriteError as error:
            skipped.append({"id": claim_id, "reason": error.detail})
            continue
        claim.ai_review = {**claim.ai_review, "bulk_accept_batch_id": batch_id}
        record_audit(
            db,
            user=user,
            project_id=project_id,
            entity_type="claim",
            entity_id=claim.id,
            action="ai_review_bulk_accepted",
            actor="human",
            before=before,
            after=claim.ai_review,
            batch_id=batch_id,
        )
        accepted.append(claim_to_dict(claim))
    db.commit()
    return {"batch_id": batch_id, "accepted_count": len(accepted), "accepted": accepted, "skipped": skipped}


@app.post("/api/projects/{project_id}/ai-reviews/bulk-accept/undo")
def bulk_ai_review_accept_undo(
    project_id: int,
    body: BulkAiReviewUndoBody,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    project = owned_project(db, user, project_id)
    undone = []
    for paper in project_papers(db, project):
        for claim in paper.claims:
            review = claim.ai_review if isinstance(claim.ai_review, dict) else {}
            if (
                review.get("status") != "accepted"
                or review.get("bulk_accept_batch_id") != body.batch_id
                or claim.verdict_source != "grokbot_accepted"
            ):
                continue
            before = dict(review)
            claim.verdict = None
            claim.verdict_source = None
            claim.ai_review = {
                **review,
                "status": "pending",
                "bulk_undone_at": utc_iso_now(),
            }
            claim.ai_review.pop("bulk_accept_batch_id", None)
            record_audit(
                db,
                user=user,
                project_id=project_id,
                entity_type="claim",
                entity_id=claim.id,
                action="ai_review_bulk_accept_undone",
                actor="human",
                before=before,
                after=claim.ai_review,
                batch_id=body.batch_id,
            )
            undone.append(claim.id)
    db.commit()
    return {"batch_id": body.batch_id, "undone_count": len(undone), "undone_ids": undone}


@app.get("/api/projects/{project_id}/papers/{paper_id}/export.md", response_class=PlainTextResponse)
def export_paper(
    project_id: int,
    paper_id: int,
    exclude_bulk: bool = False,
    include_unaudited: bool = False,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> str:
    return paper_markdown(
        owned_paper(db, user, project_id, paper_id),
        exclude_bulk=exclude_bulk,
        include_unaudited=include_unaudited,
    )


@app.get("/api/projects/{project_id}/review.md", response_class=PlainTextResponse)
def export_review_markdown(
    project_id: int,
    exclude_bulk: bool = False,
    include_unaudited: bool = False,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    project = owned_project(db, user, project_id)
    papers = project_papers(db, project)
    return PlainTextResponse(
        review_markdown(
            papers,
            compose_project_prompt(project),
            exclude_bulk=exclude_bulk,
            include_unaudited=include_unaudited,
        ),
        media_type="text/markdown",
        headers={"Content-Disposition": 'attachment; filename="literature-review.md"'},
    )


@app.get("/api/projects/{project_id}/review.csv")
def export_review_csv(
    project_id: int,
    exclude_bulk: bool = False,
    include_unaudited: bool = False,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    project = owned_project(db, user, project_id)
    papers = project_papers(db, project)
    return PlainTextResponse(
        review_csv(papers, exclude_bulk=exclude_bulk, include_unaudited=include_unaudited),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="literature-review.csv"'},
    )


@app.get("/api/projects/{project_id}/bibliography.bib")
def export_bibliography(
    project_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    project = owned_project(db, user, project_id)
    bibtex = bibliography_bib(project_papers(db, project))
    return Response(
        bibtex,
        media_type="application/x-bibtex; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="bibliography.bib"'},
    )


@app.get("/api/projects/{project_id}/audit-trail.csv")
def export_audit_trail_csv(
    project_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    owned_project(db, user, project_id)
    events = list(
        db.scalars(
            select(AuditTrail)
            .where(AuditTrail.project_id == project_id, AuditTrail.user_id == user.id)
            .order_by(AuditTrail.created_at, AuditTrail.id)
        )
    )
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        ["entity_type", "entity_id", "action", "actor", "before", "after", "batch_id", "created_at"]
    )
    for event in events:
        writer.writerow(
            [
                event.entity_type,
                event.entity_id,
                event.action,
                event.actor,
                json.dumps(event.before_data, ensure_ascii=False) if event.before_data is not None else "",
                json.dumps(event.after_data, ensure_ascii=False) if event.after_data is not None else "",
                event.batch_id or "",
                event.created_at.isoformat() + "Z",
            ]
        )
    return Response(
        output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sorot-audit-trail.csv"'},
    )


@app.post("/api/projects/{project_id}/review/rewrite-from-audit", response_class=PlainTextResponse)
def rewrite_review_from_audit(
    project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    project = owned_project(db, user, project_id)
    papers = project_papers(db, project)
    for paper in papers:
        if is_discarded(paper.screening) or not paper.bib_selected:
            continue
        paper.column_summaries = summaries_from_correct_claims(paper)
    db.commit()
    papers = project_papers(db, owned_project(db, user, project_id))
    return PlainTextResponse(
        review_markdown(papers, compose_project_prompt(project)),
        media_type="text/plain; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/projects/{project_id}/review-preview", response_class=PlainTextResponse)
def preview_review_markdown(
    project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> str:
    project = owned_project(db, user, project_id)
    papers = project_papers(db, project)
    return PlainTextResponse(
        review_markdown(papers, compose_project_prompt(project)),
        media_type="text/plain; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


# ---------- frontend (Vite React build in frontend/dist) ----------


def _spa_index() -> FileResponse:
    index = FRONTEND_DIST / "index.html"
    if not index.is_file():
        raise HTTPException(
            status_code=503,
            detail="Frontend not built. Run: cd frontend && npm install && npm run build",
        )
    return FileResponse(index)


def _require_session(request: Request) -> None:
    if request.session.get("user_id") is None:
        raise HTTPException(status_code=401)


@app.get("/", include_in_schema=False)
def index():
    return _spa_index()


@app.get("/login", include_in_schema=False)
def login_page():
    return _spa_index()


@app.get("/projects", include_in_schema=False)
@app.get("/projects/{_rest:path}", include_in_schema=False)
def projects_spa(request: Request, _rest: str = ""):
    if request.session.get("user_id") is None:
        return RedirectResponse("/login")
    return _spa_index()


@app.get("/settings", include_in_schema=False)
@app.get("/settings/{_rest:path}", include_in_schema=False)
def settings_spa(request: Request, _rest: str = ""):
    if request.session.get("user_id") is None:
        return RedirectResponse("/login")
    return _spa_index()


@app.get("/api/health")
def api_health() -> dict:
    return {"status": "ok"}


@app.get("/evals", include_in_schema=False)
def evals_spa(request: Request):
    if request.session.get("user_id") is None:
        return RedirectResponse("/login")
    return _spa_index()


@app.get("/privacy", include_in_schema=False)
@app.get("/terms", include_in_schema=False)
@app.get("/documentations", include_in_schema=False)
@app.get("/documentations/{_rest:path}", include_in_schema=False)
def legal_spa(_rest: str = ""):
    return _spa_index()


@app.post("/api/account/consent")
def accept_terms_consent(
    body: dict,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    version = str(body.get("terms_version") or "v1").strip()[:32]
    user.terms_accepted_at = utc_now()
    user.terms_version = version
    db.commit()
    return {
        "terms_version": user.terms_version,
        "terms_accepted_at": user.terms_accepted_at.isoformat() + "Z",
    }


app.include_router(evals_router.router)


_assets_dir = FRONTEND_DIST / "assets"
if _assets_dir.is_dir():
    app.mount("/assets", StaticFiles(directory=_assets_dir), name="assets")


@app.get("/{name}", include_in_schema=False)
def frontend_root_static(name: str):
    """Serve Vite public/ files copied to dist root (favicon, app icons, manifest)."""
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise HTTPException(status_code=404, detail="Not found")
    # Keep SPA / API paths from being swallowed if registration order changes.
    if name in {"api", "assets", "documentations", "evals", "login", "privacy", "projects", "settings", "terms", "docs", "openapi.json", "redoc"}:
        raise HTTPException(status_code=404, detail="Not found")
    candidate = (FRONTEND_DIST / name).resolve()
    try:
        candidate.relative_to(FRONTEND_DIST.resolve())
    except ValueError as error:
        raise HTTPException(status_code=404, detail="Not found") from error
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(candidate)
