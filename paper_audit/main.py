"""FastAPI app: JSON API under /api, static frontend at /."""

from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from starlette.middleware.sessions import SessionMiddleware

from paper_audit import extract, sample
from paper_audit.auth import current_user, verify_password
from paper_audit.config import settings
from paper_audit.db import get_db
from paper_audit.export import paper_markdown, review_csv, review_markdown
from paper_audit.models import VERDICTS, Claim, Paper, Paragraph, User
from paper_audit.pdf import ParsedParagraph, PdfParseError, parse_pdf
from paper_audit.verify import find_number_warnings, locate_quote

STATIC_DIR = Path(__file__).parent / "static"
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


# ---------- serialization ----------


def claim_to_dict(claim: Claim) -> dict:
    return {
        "id": claim.id,
        "column": claim.column_name,
        "kind": claim.kind,
        "text": claim.text,
        "quote": claim.quote,
        "rationale": claim.rationale,
        "verification_status": claim.verification_status,
        "highlight_segments": claim.highlight_segments,
        "number_warnings": claim.number_warnings,
        "verdict": claim.verdict,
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
        "paragraphs": [
            {"page_number": paragraph.page_number, "text": paragraph.text} for paragraph in paper.paragraphs
        ],
        "claims": [claim_to_dict(claim) for claim in paper.claims],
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


def save_paper(
    db: Session,
    user: User,
    filename: str,
    paragraphs: list[ParsedParagraph],
    extraction: extract.Extraction,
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
    claims = []
    for index, extracted in enumerate(extraction.claims):
        if extracted.kind == "extract":
            location = locate_quote(extracted.quote, paragraph_texts)
            status, segments = location.status, location.segments
            warnings = find_number_warnings(extracted.text, extracted.quote)
        else:
            status, segments, warnings = "none", [], []
        claims.append(
            Claim(
                position=index,
                column_name=extracted.column,
                kind=extracted.kind,
                text=extracted.text,
                quote=extracted.quote,
                rationale=extracted.rationale,
                verification_status=status,
                highlight_segments=segments,
                number_warnings=warnings,
            )
        )
    paper.claims = claims
    db.add(paper)
    db.commit()
    return owned_paper(db, user, paper.id)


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
    return {"llm_configured": extract.credentials_configured(), "model": settings.anthropic_model}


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
    return paper_detail(save_paper(db, user, file.filename or "paper.pdf", paragraphs, extraction))


@app.post("/api/papers/sample")
def add_sample_paper(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    paper = save_paper(
        db, user, sample.SAMPLE_FILENAME, sample.SAMPLE_PARAGRAPHS, sample.SAMPLE_EXTRACTION
    )
    return paper_detail(paper)


@app.get("/api/papers/{paper_id}")
def get_paper(paper_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return paper_detail(owned_paper(db, user, paper_id))


@app.delete("/api/papers/{paper_id}")
def delete_paper(paper_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    db.delete(owned_paper(db, user, paper_id))
    db.commit()
    return {"ok": True}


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
        if claim.kind != "draft":
            raise HTTPException(status_code=422, detail="Only draft claims can be edited")
        claim.text = body.text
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


# ---------- frontend ----------


@app.get("/", include_in_schema=False)
def index(request: Request):
    if request.session.get("user_id") is None:
        return RedirectResponse("/login")
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/login", include_in_schema=False)
def login_page():
    return FileResponse(STATIC_DIR / "login.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
