"""Versioned relevance rescoring for existing papers."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from collections import defaultdict
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from threading import Lock

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.ai_prompts import system_prompt_for
from app.db import SessionLocal
from app.extract import ExtractionError
from app.llm_trace import TraceContext, trace_context
from app.models import AuditTrail, Paper, Project, User
from app.pdf import ParsedParagraph
from app.project_prompt import compose_project_prompt
from app.screening import (
    RELEVANCE_RUBRIC_VERSION,
    apply_relevance_result,
    normalize_screening,
)
from app.screening_extract import run_screening_suggestion

logger = logging.getLogger(__name__)

RESCORE_CONCURRENCY = 3
RESCORE_MAX_ATTEMPTS = 3
RESCORE_BACKOFF_SECONDS = 1


def _utc_iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def outdated_papers(db: Session, project_id: int | None = None) -> dict[int, list[int]]:
    statement = select(Paper.id, Paper.project_id, Paper.screening).order_by(Paper.id)
    if project_id is not None:
        statement = statement.where(Paper.project_id == project_id)
    grouped: dict[int, list[int]] = defaultdict(list)
    for paper_id, pid, raw_screening in db.execute(statement):
        if normalize_screening(raw_screening)["relevance_rubric_version"] < RELEVANCE_RUBRIC_VERSION:
            grouped[pid].append(paper_id)
    return dict(grouped)


def has_human_screening_edit(db: Session, paper_id: int, field: str, value: object) -> bool:
    if value is None or value == "":
        return False
    events = db.scalars(
        select(AuditTrail).where(
            AuditTrail.entity_type == "paper_screening",
            AuditTrail.entity_id == paper_id,
            AuditTrail.actor == "human",
        )
    )
    for event in events:
        before = event.before_data if isinstance(event.before_data, dict) else {}
        after = event.after_data if isinstance(event.after_data, dict) else {}
        if before.get(field) != after.get(field) and after.get(field) == value:
            return True
    return False


def rescore_paper(
    paper_id: int, session_factory: Callable[[], Session] | None = None
) -> str:
    """Return up/down/unchanged; raise after retryable model errors."""
    factory = session_factory or SessionLocal
    with factory() as db:
        paper = db.scalar(
            select(Paper)
            .where(Paper.id == paper_id)
            .options(selectinload(Paper.paragraphs))
        )
        if paper is None:
            raise ValueError(f"Paper {paper_id} no longer exists.")
        initial = normalize_screening(paper.screening)
        if initial["relevance_rubric_version"] >= RELEVANCE_RUBRIC_VERSION:
            return "unchanged"
        project = db.get(Project, paper.project_id)
        user = db.get(User, paper.user_id)
        if project is None or user is None:
            raise ValueError(f"Paper {paper_id} has no project or owner.")
        paragraphs = [
            ParsedParagraph(page_number=paragraph.page_number, text=paragraph.text)
            for paragraph in paper.paragraphs
        ]
        project_prompt = compose_project_prompt(project)
        prompt_overrides = user.ai_prompts
        paper_user_id = paper.user_id
        paper_project_id = paper.project_id
        preserve_manual_relevance = initial["relevance_source"] == "human" or (
            has_human_screening_edit(db, paper_id, "relevance", initial["relevance"])
        )
        preserve_manual_reason = initial["relevance_reason_source"] == "human" or (
            has_human_screening_edit(
                db, paper_id, "relevance_reason", initial["relevance_reason"]
            )
        )
        previous_scored_at = (
            paper.created_at.replace(tzinfo=timezone.utc).isoformat()
            if paper.created_at
            else None
        )

    if not paragraphs:
        raise ValueError(f"Paper {paper_id} has no extracted text to score.")

    suggestion = None
    with trace_context(
        TraceContext(
            purpose="screening",
            user_id=paper_user_id,
            project_id=paper_project_id,
            paper_id=paper_id,
            prompt_id="screening",
        )
    ):
        for attempt in range(RESCORE_MAX_ATTEMPTS):
            try:
                suggestion = run_screening_suggestion(
                    paragraphs,
                    project_prompt,
                    system_prompt=system_prompt_for(prompt_overrides, "screening"),
                )
                break
            except ExtractionError:
                if attempt + 1 == RESCORE_MAX_ATTEMPTS:
                    logger.exception(
                        "Relevance rescore failed for paper %s after %s attempts",
                        paper_id,
                        RESCORE_MAX_ATTEMPTS,
                    )
                    raise
                delay = RESCORE_BACKOFF_SECONDS * (2**attempt)
                logger.warning(
                    "Relevance rescore attempt %s/%s failed for paper %s; retrying in %ss",
                    attempt + 1,
                    RESCORE_MAX_ATTEMPTS,
                    paper_id,
                    delay,
                    exc_info=True,
                )
                time.sleep(delay)

    if suggestion is None:
        raise RuntimeError("The relevance scorer completed without a result.")
    scored_at = _utc_iso_now()
    with factory() as db:
        paper = db.scalar(select(Paper).where(Paper.id == paper_id).with_for_update())
        if paper is None:
            raise ValueError(f"Paper {paper_id} no longer exists.")
        current = normalize_screening(paper.screening)
        if current["relevance_rubric_version"] >= RELEVANCE_RUBRIC_VERSION:
            return "unchanged"
        old_score = current["relevance"]
        paper.screening = apply_relevance_result(
            paper.screening,
            relevance=suggestion.relevance,
            reason=suggestion.relevance_reason,
            basis=suggestion.relevance_basis,
            scored_at=scored_at,
            previous_scored_at=previous_scored_at,
            preserve_manual_relevance=preserve_manual_relevance,
            preserve_manual_reason=preserve_manual_reason,
        )
        new_score = normalize_screening(paper.screening)["relevance"]
        db.commit()

    if old_score is None and new_score is not None:
        return "new"
    if old_score is None or new_score is None or old_score == new_score:
        return "unchanged"
    return "up" if new_score > old_score else "down"


def _run_paper(
    paper_id: int, session_factory: Callable[[], Session] | None = None
) -> str:
    try:
        return rescore_paper(paper_id, session_factory)
    except Exception:
        logger.exception("Relevance rescore failed for paper %s", paper_id)
        return "failed"


class RelevanceRescoreQueue:
    def __init__(self) -> None:
        self._lock = Lock()
        self._executor = ThreadPoolExecutor(
            max_workers=RESCORE_CONCURRENCY, thread_name_prefix="relevance-rescore"
        )
        self._jobs: dict[int, dict] = {}

    def start(self, project_id: int | None = None, db: Session | None = None) -> list[dict]:
        if db is not None:
            grouped = outdated_papers(db, project_id)
            session_factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
        else:
            with SessionLocal() as session:
                grouped = outdated_papers(session, project_id)
            session_factory = SessionLocal
        project_ids = sorted(grouped) if project_id is None else [project_id]
        started = []
        for pid in project_ids:
            paper_ids = grouped.get(pid, [])
            with self._lock:
                previous = self._jobs.get(pid)
                if previous and previous["running"]:
                    started.append(dict(previous))
                    continue
                if not paper_ids and previous:
                    started.append(dict(previous))
                    continue
                job = {
                    "project_id": pid,
                    "rubric_version": RELEVANCE_RUBRIC_VERSION,
                    "total": len(paper_ids),
                    "done": 0,
                    "completed": 0,
                    "failed": 0,
                    "pending": len(paper_ids),
                    "moved_up": 0,
                    "moved_down": 0,
                    "newly_scored": 0,
                    "unchanged": 0,
                    "running": bool(paper_ids),
                    "started_at": _utc_iso_now(),
                    "finished_at": None if paper_ids else _utc_iso_now(),
                }
                self._jobs[pid] = job
                started.append(dict(job))
            for paper_id in paper_ids:
                future = self._executor.submit(_run_paper, paper_id, session_factory)
                future.add_done_callback(
                    lambda result, current_pid=pid: self._complete(current_pid, result)
                )
            logger.info(
                "Relevance rescore project=%s total=%s done=0 failed=0",
                pid,
                len(paper_ids),
            )
        return started

    def start_all(self) -> list[dict]:
        return self.start()

    def _complete(self, project_id: int, future: Future) -> None:
        try:
            result = future.result()
        except Exception:
            logger.exception("Relevance rescore worker ended unexpectedly")
            result = "failed"
        with self._lock:
            job = self._jobs[project_id]
            job["completed"] += 1
            if result == "failed":
                job["failed"] += 1
            else:
                job["done"] += 1
                if result == "up":
                    job["moved_up"] += 1
                elif result == "down":
                    job["moved_down"] += 1
                elif result == "new":
                    job["newly_scored"] += 1
                else:
                    job["unchanged"] += 1
            job["pending"] = max(0, job["total"] - job["completed"])
            if job["completed"] == job["total"]:
                job["running"] = False
                job["finished_at"] = _utc_iso_now()
            logger.info(
                "Relevance rescore project=%s total=%s done=%s failed=%s",
                project_id,
                job["total"],
                job["done"],
                job["failed"],
            )

    def status(self, project_id: int, db: Session | None = None) -> dict:
        with self._lock:
            job = self._jobs.get(project_id)
            if job is not None:
                return dict(job)
        if db is None:
            with SessionLocal() as session:
                stale = outdated_papers(session, project_id).get(project_id, [])
        else:
            stale = outdated_papers(db, project_id).get(project_id, [])
        return {
            "project_id": project_id,
            "rubric_version": RELEVANCE_RUBRIC_VERSION,
            "total": len(stale),
            "done": 0,
            "completed": 0,
            "failed": 0,
            "pending": len(stale),
            "moved_up": 0,
            "moved_down": 0,
            "newly_scored": 0,
            "unchanged": 0,
            "running": False,
            "started_at": None,
            "finished_at": None,
        }

    def close(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=False)


rescore_queue = RelevanceRescoreQueue()


def run_rescore_command(project_id: int | None = None) -> dict:
    with SessionLocal() as db:
        grouped = outdated_papers(db, project_id)
    paper_ids = [paper_id for ids in grouped.values() for paper_id in ids]
    result = {
        "total": len(paper_ids),
        "done": 0,
        "completed": 0,
        "failed": 0,
        "moved_up": 0,
        "moved_down": 0,
        "newly_scored": 0,
        "unchanged": 0,
    }
    logger.info("Starting CLI relevance rescore total=%s", result["total"])
    with ThreadPoolExecutor(max_workers=RESCORE_CONCURRENCY) as executor:
        futures = {
            executor.submit(_run_paper, paper_id, SessionLocal): paper_id for paper_id in paper_ids
        }
        for future in as_completed(futures):
            outcome = future.result()
            result["completed"] += 1
            if outcome == "failed":
                result["failed"] += 1
            else:
                result["done"] += 1
                if outcome == "up":
                    result["moved_up"] += 1
                elif outcome == "down":
                    result["moved_down"] += 1
                elif outcome == "new":
                    result["newly_scored"] += 1
                else:
                    result["unchanged"] += 1
            logger.info(
                "CLI relevance rescore total=%s done=%s failed=%s",
                result["total"],
                result["done"],
                result["failed"],
            )
    return result
