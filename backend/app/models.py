"""ORM models. Schema changes go through Alembic (see alembic/versions)."""

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

COLUMN_NAMES = ("Problem", "Method", "Finding", "Limitations", "So what")
CLAIM_KINDS = ("extract", "inference", "draft")
VERDICTS = ("correct", "wrong", "unsure")
GROKBOT_VERDICTS = ("correct", "partly_correct", "incorrect", "not_found")
VERDICT_SOURCES = ("human", "bulk", "grokbot_accepted")
QUOTE_SUPPORT_STATUSES = ("supported", "partial", "unsupported", "unchecked")
GROKBOT_ACCEPT_DEFAULT = {
    "correct": "correct",
    "partly_correct": "wrong",
    "incorrect": "wrong",
    "not_found": "unsure",
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    project_description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    ai_prompts: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)

    projects: Mapped[list["Project"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", order_by="Project.created_at"
    )
    papers: Mapped[list["Paper"]] = relationship(back_populates="user", cascade="all, delete-orphan")

class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    prefix: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user: Mapped[User] = relationship()


class AuditTrail(Base):
    __tablename__ = "audit_trail"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(16), nullable=False)
    before_data: Mapped[dict | None] = mapped_column("before", JSON, nullable=True)
    after_data: Mapped[dict | None] = mapped_column("after", JSON, nullable=True)
    batch_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="Untitled project")
    question: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    settings: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped[User] = relationship(back_populates="projects")
    papers: Mapped[list["Paper"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="Paper.created_at"
    )


class Paper(Base):
    __tablename__ = "papers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    authors: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    year: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    column_summaries: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    screening: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    bib_selected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    review_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    closeness_pct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    closeness_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)

    user: Mapped[User] = relationship(back_populates="papers")
    project: Mapped[Project] = relationship(back_populates="papers")
    paragraphs: Mapped[list["Paragraph"]] = relationship(
        back_populates="paper", cascade="all, delete-orphan", order_by="Paragraph.position"
    )
    claims: Mapped[list["Claim"]] = relationship(
        back_populates="paper", cascade="all, delete-orphan", order_by="Claim.position"
    )


class Paragraph(Base):
    __tablename__ = "paragraphs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    paper_id: Mapped[int] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)

    paper: Mapped[Paper] = relationship(back_populates="paragraphs")


class Claim(Base):
    __tablename__ = "claims"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    paper_id: Mapped[int] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    column_name: Mapped[str] = mapped_column(String(32), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_ai_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_ai_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    quote_support: Mapped[str] = mapped_column(String(16), nullable=False, default="unchecked")
    highlight_segments: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    highlight_rects: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    number_warnings: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    verdict_source: Mapped[str | None] = mapped_column(String(16), nullable=True)
    ai_suggestion: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ai_review: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    origin: Mapped[str] = mapped_column(String(32), nullable=False, default="initial")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    paper: Mapped[Paper] = relationship(back_populates="claims")
