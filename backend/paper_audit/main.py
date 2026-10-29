"""FastAPI app: JSON API under /api, static frontend at /."""

from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from starlette.middleware.sessions import SessionMiddleware

from paper_audit import extract, sample
from paper_audit.claims import (
    apply_quote_support,
    claim_from_extracted,
    preserve_ai_original_if_needed,
    reverify_claim,
)
from paper_audit.columns import merged_column_summaries
from paper_audit import gap_review
from paper_audit.auth import current_user, verify_password
from paper_audit.config import settings
from paper_audit.db import get_db
from paper_audit.export import paper_markdown, review_csv, review_markdown
from paper_audit.models import COLUMN_NAMES, VERDICTS, Claim, Paper, Paragraph, User
from paper_audit import pdf_storage
from paper_audit.pdf import ParsedParagraph, PdfParseError, parse_pdf

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024

app = FastAPI(title="Paper Audit")
app.add_middleware(
    SessionMiddleware, secret_key=settings.session_secret, same_site="lax", max_age=14 * 24 * 3600
)


# ---------- request bodies ----------


class LoginRequest(BaseModel):
    username: str
    password: str


class ProjectRequest(BaseModel):
    description: str


class ClaimUpdateRequest(BaseModel):
    verdict: str | None = None
    text: str | None = None
    quote: str | None = None
    reverify: bool = False


class ColumnSummariesRequest(BaseModel):
    summaries: dict[str, str]


# ---------- serialization ----------


def claim_to_dict(claim: Claim) -> dict:
    return {
        "id": claim.id,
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
        "origin": claim.origin,
    }


def paper_summary(paper: Paper) -> dict:
    audited = sum(1 for claim in paper.claims if claim.verdict)
    return {
        "id": paper.id,
        "filename": paper.filename,
        "title": paper.title,
        "authors": paper.authors,
        "year": paper.year,
        "claim_count": len(paper.claims),
        "audited_count": audited,
        "correct_count": sum(1 for claim in paper.claims if claim.verdict == "correct"),
        "not_found_count": sum(1 for claim in paper.claims if claim.verification_status == "not_found"),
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


# ---------- helpers ----------


def owned_paper(db: Session, user: User, paper_id: int) -> Paper:
    paper = db.scalar(
        select(Paper)
        .where(Paper.id == paper_id, Paper.user_id == user.id)
        .options(selectinload(Paper.paragraphs), selectinload(Paper.claims))
    )
    if paper is None:
        raise HTTPException(status_code=404, detail="Paper not found")
    return paper


def user_papers(db: Session, user: User) -> list[Paper]:
    return list(
        db.scalars(
            select(Paper)
            .where(Paper.user_id == user.id)
            .options(selectinload(Paper.paragraphs), selectinload(Paper.claims))
            .order_by(Paper.created_at, Paper.id)
        )
    )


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
    filename: str,
    paragraphs: list[ParsedParagraph],
    extraction: extract.Extraction,
    pdf_bytes: bytes | None = None,
) -> Paper:
    paragraph_texts = [paragraph.text for paragraph in paragraphs]
    paper = Paper(
        user_id=user.id,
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
    db.add(paper)
    db.commit()
    paper = owned_paper(db, user, paper.id)
    if pdf_bytes is not None:
        pdf_storage.save_pdf(paper.id, pdf_bytes)
        apply_highlight_rects(paper, pdf_bytes)
        db.commit()
        paper = owned_paper(db, user, paper.id)
    return paper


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


# ---------- project & status ----------


@app.get("/api/status")
def status(user: User = Depends(current_user)) -> dict:
    return {"llm_configured": extract.credentials_configured(), "model": settings.deepseek_model}


@app.get("/api/project")
def get_project(user: User = Depends(current_user)) -> dict:
    return {"description": user.project_description}


@app.put("/api/project")
def update_project(
    body: ProjectRequest, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    user.project_description = body.description
    db.commit()
    return {"description": user.project_description}


# ---------- papers ----------


@app.get("/api/papers")
def list_papers(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    return [paper_summary(paper) for paper in user_papers(db, user)]


@app.post("/api/papers")
def upload_paper(
    file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    pdf_bytes = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(pdf_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="PDF is larger than 50 MB")
    try:
        paragraphs = parse_pdf(pdf_bytes)
    except PdfParseError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    try:
        extraction = extract.run_extraction(paragraphs, user.project_description)
    except extract.ExtractionError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return paper_detail(
        save_paper(db, user, file.filename or "paper.pdf", paragraphs, extraction, pdf_bytes=pdf_bytes)
    )


@app.post("/api/papers/sample")
def add_sample_paper(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    paper = save_paper(
        db, user, sample.SAMPLE_FILENAME, sample.SAMPLE_PARAGRAPHS, sample.SAMPLE_EXTRACTION
    )
    return paper_detail(paper)


@app.get("/api/papers/{paper_id}")
def get_paper(paper_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    paper = owned_paper(db, user, paper_id)
    if pdf_storage.has_pdf(paper.id):
        apply_highlight_rects(paper, pdf_storage.read_pdf(paper.id))
        db.commit()
        paper = owned_paper(db, user, paper_id)
    return paper_detail(paper)


class CompletenessReviewRequest(BaseModel):
    summaries: dict[str, str] | None = None
    add_suggestions: bool = True


@app.post("/api/papers/{paper_id}/completeness-review")
def completeness_review(
    paper_id: int,
    body: CompletenessReviewRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper = owned_paper(db, user, paper_id)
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
            paragraphs, user.project_description, paper, summaries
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
        db.commit()

    paper = owned_paper(db, user, paper_id)
    return {
        "review": review.model_dump(),
        "added_claim_ids": added_ids,
        "paper": paper_detail(paper),
    }


@app.put("/api/papers/{paper_id}/summaries")
def update_column_summaries(
    paper_id: int,
    body: ColumnSummariesRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper = owned_paper(db, user, paper_id)
    updated = dict(paper.column_summaries or {})
    for column in COLUMN_NAMES:
        if column in body.summaries:
            updated[column] = body.summaries[column]
    paper.column_summaries = updated
    db.commit()
    return paper_detail(owned_paper(db, user, paper_id))


@app.delete("/api/papers/{paper_id}")
def delete_paper(paper_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    paper = owned_paper(db, user, paper_id)
    pdf_storage.delete_pdf(paper_id)
    db.delete(paper)
    db.commit()
    return {"ok": True}


@app.get("/api/papers/{paper_id}/file")
def get_paper_file(paper_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_paper(db, user, paper_id)
    if not pdf_storage.has_pdf(paper_id):
        raise HTTPException(status_code=404, detail="No PDF stored for this paper")
    try:
        pdf_bytes = pdf_storage.read_pdf(paper_id)
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail="No PDF stored for this paper") from error
    return Response(content=pdf_bytes, media_type="application/pdf")


@app.post("/api/papers/{paper_id}/file")
def attach_paper_file(
    paper_id: int,
    file: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper = owned_paper(db, user, paper_id)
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
    return paper_detail(owned_paper(db, user, paper_id))


@app.put("/api/papers/{paper_id}/claims/{claim_id}")
def update_claim(
    paper_id: int,
    claim_id: int,
    body: ClaimUpdateRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper = owned_paper(db, user, paper_id)
    claim = next((claim for claim in paper.claims if claim.id == claim_id), None)
    if claim is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    if body.verdict is not None:
        if body.verdict not in VERDICTS:
            raise HTTPException(status_code=422, detail=f"verdict must be one of {VERDICTS}")
        claim.verdict = body.verdict
    if body.text is not None:
        if claim.kind not in ("draft", "extract", "inference"):
            raise HTTPException(status_code=422, detail="This claim type cannot be edited")
        preserve_ai_original_if_needed(claim, body.text, body.quote)
        claim.text = body.text
    if body.quote is not None:
        if claim.kind not in ("extract", "inference"):
            raise HTTPException(status_code=422, detail="Only extract or inference claims can have a quote")
        preserve_ai_original_if_needed(claim, body.text, body.quote)
        claim.quote = body.quote or None

    should_reverify = body.reverify or body.quote is not None
    if should_reverify and claim.kind in ("extract", "inference"):
        pdf_bytes = pdf_storage.read_pdf(paper.id) if pdf_storage.has_pdf(paper.id) else None
        reverify_claim(claim, paper, pdf_bytes)

    db.commit()
    return claim_to_dict(claim)


# ---------- exports ----------


@app.get("/api/papers/{paper_id}/export.md", response_class=PlainTextResponse)
def export_paper(paper_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> str:
    return paper_markdown(owned_paper(db, user, paper_id))


@app.get("/api/review.md", response_class=PlainTextResponse)
def export_review_markdown(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return PlainTextResponse(
        review_markdown(user_papers(db, user), user.project_description),
        media_type="text/markdown",
        headers={"Content-Disposition": 'attachment; filename="literature-review.md"'},
    )


@app.get("/api/review.csv")
def export_review_csv(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return PlainTextResponse(
        review_csv(user_papers(db, user)),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="literature-review.csv"'},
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


@app.get("/", include_in_schema=False)
def index(request: Request):
    if request.session.get("user_id") is None:
        return RedirectResponse("/login")
    return _spa_index()


@app.get("/login", include_in_schema=False)
def login_page():
    return _spa_index()


_assets_dir = FRONTEND_DIST / "assets"
if _assets_dir.is_dir():
    app.mount("/assets", StaticFiles(directory=_assets_dir), name="assets")
