"""Project question lock / amend helpers."""

from datetime import datetime, timezone

from fastapi import HTTPException

from paper_audit.models import Project
from paper_audit.project_prompt import SECTION_PROMPT_LABELS, blank_question

QUESTION_FIELDS = ("why", "rq", "plan", "hyp", "validation", "falsify")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat()


def normalize_question(raw: dict | None) -> dict:
    base = blank_question()
    if not raw:
        return base
    for key in QUESTION_FIELDS:
        if key in raw and raw[key] is not None:
            base[key] = str(raw[key])
    if raw.get("locked_at"):
        base["locked_at"] = raw["locked_at"]
    base["amendments"] = list(raw.get("amendments") or [])
    return base


def question_is_locked(project: Project) -> bool:
    return bool((project.question or {}).get("locked_at"))


def update_question(
    project: Project,
    *,
    why: str | None = None,
    rq: str | None = None,
    plan: str | None = None,
    hyp: str | None = None,
    validation: str | None = None,
    falsify: str | None = None,
    amend: bool = False,
    reason: str = "",
) -> None:
    q = normalize_question(project.question)
    locked = bool(q.get("locked_at"))
    if locked and not amend:
        raise HTTPException(status_code=422, detail="Question is locked. Use amend with a reason to change it.")
    if amend and not reason.strip():
        raise HTTPException(status_code=422, detail="Amendment reason is required.")

    incoming = {}
    if why is not None:
        incoming["why"] = why
    if rq is not None:
        incoming["rq"] = rq
    if plan is not None:
        incoming["plan"] = plan
    if hyp is not None:
        incoming["hyp"] = hyp
    if validation is not None:
        incoming["validation"] = validation
    if falsify is not None:
        incoming["falsify"] = falsify

    changed = []
    for key, value in incoming.items():
        if q.get(key) != value:
            changed.append(key)
            q[key] = value

    if amend and changed:
        q.setdefault("amendments", []).append(
            {"at": utc_now_iso(), "reason": reason.strip(), "changed": changed}
        )
    project.question = q


def lock_question(project: Project) -> None:
    q = normalize_question(project.question)
    for key in QUESTION_FIELDS:
        if not (q.get(key) or "").strip():
            label = SECTION_PROMPT_LABELS.get(key, key)
            raise HTTPException(status_code=422, detail=f"{label} is required before locking.")
    if q.get("locked_at"):
        raise HTTPException(status_code=422, detail="Question is already locked.")
    q["locked_at"] = utc_now_iso()
    project.question = q
