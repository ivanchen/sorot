"""Grokbot write helpers: AI suggestions that never overwrite human decisions."""

from __future__ import annotations

import secrets
import time
from collections import defaultdict
from datetime import datetime, timezone
from threading import Lock
from typing import Any

from app.claims import claim_from_extracted, reverify_claim
from app.extract import ExtractedClaim
from app.models import (
    COLUMN_NAMES,
    GROKBOT_ACCEPT_DEFAULT,
    GROKBOT_VERDICTS,
    VERDICTS,
    Claim,
    Paper,
    Project,
)
from app.screening import DECISION_VALUES, RELEVANCE_VALUES, normalize_screening

BULK_MAX_ITEMS = 200
RATE_LIMIT_PER_MINUTE = 60
ORIGIN_GROKBOT_SUGGESTION = "grokbot_suggestion"
ORIGIN_GROKBOT_ACCEPTED = "grokbot_accepted"

DEFAULT_COMPLETENESS_CHECKLIST: dict[str, list[str]] = {
    "Problem": ["RQ/goal", "gap", "contribution"],
    "Method": [
        "design (within/between)",
        "participants (n, siapa, rekrutmen)",
        "conditions/IV",
        "task",
        "measures/DV",
        "procedure",
        "analysis",
        "pilot",
    ],
    "Finding": ["hasil utama + angka/CI", "efek per kondisi"],
    "Limitations": ["explicit limitation", "future work", "threats to validity"],
}

_rate_lock = Lock()
_rate_buckets: dict[str, list[float]] = defaultdict(list)


class GrokbotWriteError(Exception):
    def __init__(self, detail: str, status_code: int = 422):
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


def new_batch_id() -> str:
    return f"gb_{secrets.token_urlsafe(12)}"


def utc_iso_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def check_rate_limit(key: str) -> None:
    now = time.monotonic()
    window = 60.0
    with _rate_lock:
        stamps = [t for t in _rate_buckets[key] if now - t < window]
        if len(stamps) >= RATE_LIMIT_PER_MINUTE:
            _rate_buckets[key] = stamps
            raise GrokbotWriteError("Rate limit exceeded (60 requests/minute).", status_code=429)
        stamps.append(now)
        _rate_buckets[key] = stamps


def is_human_locked(claim: Claim) -> bool:
    return claim.verdict_source in ("human", "bulk")


def is_grokbot_pending(claim: Claim) -> bool:
    return claim.verdict_source == "grokbot"


def is_pending_claim_suggestion(claim: Claim) -> bool:
    return claim.origin == ORIGIN_GROKBOT_SUGGESTION


def is_ai_pending_review(claim: Claim) -> bool:
    return is_grokbot_pending(claim) or is_pending_claim_suggestion(claim)


def human_audited(claim: Claim) -> bool:
    return claim.verdict is not None and claim.verdict_source in ("human", "bulk")


def validate_evidence(paper: Paper, evidence: list[dict] | None) -> list[dict]:
    if not evidence:
        return []
    by_position = {p.position: p for p in paper.paragraphs}
    cleaned: list[dict] = []
    for item in evidence:
        if not isinstance(item, dict):
            raise GrokbotWriteError("Each evidence item must be an object.")
        try:
            paragraph = int(item["paragraph"])
        except (KeyError, TypeError, ValueError) as error:
            raise GrokbotWriteError("evidence.paragraph must be an integer position.") from error
        quote = item.get("quote")
        if not isinstance(quote, str) or not quote:
            raise GrokbotWriteError("evidence.quote must be a non-empty string.")
        para = by_position.get(paragraph)
        if para is None:
            # Also allow index into ordered paragraphs list if clients send 0-based index
            ordered = list(paper.paragraphs)
            if 0 <= paragraph < len(ordered):
                para = ordered[paragraph]
            else:
                raise GrokbotWriteError(f"Paragraph {paragraph} not found on this paper.")
        if quote not in para.text:
            raise GrokbotWriteError(
                f"evidence quote is not an exact substring of paragraph {paragraph}."
            )
        page = item.get("page")
        if page is not None:
            try:
                page_i = int(page)
            except (TypeError, ValueError) as error:
                raise GrokbotWriteError("evidence.page must be an integer.") from error
            if page_i != para.page_number:
                raise GrokbotWriteError(
                    f"evidence.page {page_i} does not match paragraph page {para.page_number}."
                )
        cleaned.append(
            {
                "paragraph": para.position,
                "page": para.page_number,
                "quote": quote,
            }
        )
    return cleaned


def apply_claim_audit(
    claim: Claim,
    paper: Paper,
    *,
    verdict: str,
    evidence: list[dict] | None,
    note: str | None,
    suggested_text: str | None,
    column_flag: str | None,
    batch_id: str,
) -> Claim:
    if verdict not in GROKBOT_VERDICTS:
        raise GrokbotWriteError(f"verdict must be one of {GROKBOT_VERDICTS}")
    if is_human_locked(claim):
        raise GrokbotWriteError(
            "Cannot overwrite a human or bulk-accepted verdict.",
            status_code=409,
        )
    cleaned_evidence = validate_evidence(paper, evidence)
    suggestion = {
        "verdict": verdict,
        "evidence": cleaned_evidence,
        "note": (note or "")[:2000],
        "suggested_text": suggested_text,
        "column_flag": column_flag,
        "suggested_by": "grokbot",
        "suggested_at": utc_iso_now(),
        "batch_id": batch_id,
    }
    claim.ai_suggestion = suggestion
    claim.verdict = verdict
    claim.verdict_source = "grokbot"
    return claim


def clear_claim_grokbot_suggestion(claim: Claim, *, batch_id: str | None = None) -> bool:
    if not is_grokbot_pending(claim):
        return False
    suggestion = claim.ai_suggestion or {}
    if batch_id is not None and suggestion.get("batch_id") != batch_id:
        return False
    claim.ai_suggestion = None
    claim.verdict = None
    claim.verdict_source = None
    return True


def accept_claim_suggestion(
    claim: Claim,
    *,
    verdict: str | None = None,
    apply_suggested_text: bool = False,
) -> Claim:
    if not is_grokbot_pending(claim):
        raise GrokbotWriteError("Claim has no Grokbot suggestion to accept.", status_code=409)
    suggestion = claim.ai_suggestion or {}
    mapped = verdict or GROKBOT_ACCEPT_DEFAULT.get(suggestion.get("verdict") or "", "unsure")
    if mapped not in VERDICTS:
        raise GrokbotWriteError(f"verdict must be one of {VERDICTS}")
    if apply_suggested_text and suggestion.get("suggested_text"):
        claim.text = str(suggestion["suggested_text"])
    claim.verdict = mapped
    claim.verdict_source = "human"
    claim.ai_suggestion = {
        **suggestion,
        "accepted_at": utc_iso_now(),
        "accepted_as": mapped,
    }
    return claim


def reject_claim_suggestion(claim: Claim) -> Claim:
    if not is_grokbot_pending(claim) and not claim.ai_suggestion:
        raise GrokbotWriteError("Claim has no Grokbot suggestion to reject.", status_code=409)
    claim.ai_suggestion = None
    if is_grokbot_pending(claim):
        claim.verdict = None
        claim.verdict_source = None
    return claim


def apply_screening_suggestion(
    paper: Paper,
    *,
    decision: str,
    relevance: int | None,
    reason: str,
    evidence: list[dict] | None,
    batch_id: str,
) -> dict:
    if decision not in ("core", "backup", "discard"):
        raise GrokbotWriteError("decision must be core, backup, or discard.")
    if relevance is not None and relevance not in RELEVANCE_VALUES and relevance != 0:
        raise GrokbotWriteError("relevance must be 0, 1, 2, or 3.")
    cleaned_evidence = validate_evidence(paper, evidence)
    screening = normalize_screening(paper.screening)
    # Preserve existing human decision / fields; only set ai_suggestion.
    raw = dict(paper.screening or {})
    raw.update(screening)
    suggestion = {
        "decision": decision,
        "relevance": relevance,
        "reason": (reason or "")[:2000],
        "evidence": cleaned_evidence,
        "suggested_by": "grokbot",
        "suggested_at": utc_iso_now(),
        "batch_id": batch_id,
    }
    raw["ai_suggestion"] = suggestion
    paper.screening = raw
    return suggestion


def clear_screening_suggestion(paper: Paper, *, batch_id: str | None = None) -> bool:
    raw = dict(paper.screening or {})
    suggestion = raw.get("ai_suggestion")
    if not isinstance(suggestion, dict):
        return False
    if batch_id is not None and suggestion.get("batch_id") != batch_id:
        return False
    raw.pop("ai_suggestion", None)
    paper.screening = raw
    return True


def accept_screening_suggestion(paper: Paper) -> dict:
    raw = dict(paper.screening or {})
    suggestion = raw.get("ai_suggestion")
    if not isinstance(suggestion, dict):
        raise GrokbotWriteError("No screening AI suggestion to accept.", status_code=409)
    decision = suggestion.get("decision") or ""
    if decision not in DECISION_VALUES or decision == "":
        raise GrokbotWriteError("AI suggestion has an invalid decision.")
    screening = normalize_screening(raw)
    screening["decision"] = decision
    if suggestion.get("relevance") in RELEVANCE_VALUES:
        screening["relevance"] = suggestion["relevance"]
    if suggestion.get("reason"):
        screening["relevance_reason"] = str(suggestion["reason"])[:800]
    screening["ai_suggestion"] = None
    # Drop ai_suggestion key
    out = {k: v for k, v in screening.items() if k != "ai_suggestion"}
    paper.screening = out
    return out


def reject_screening_suggestion(paper: Paper) -> dict:
    if not clear_screening_suggestion(paper):
        raise GrokbotWriteError("No screening AI suggestion to reject.", status_code=409)
    return normalize_screening(paper.screening)


def audit_progress(papers: list[Paper]) -> dict[str, Any]:
    unaudited = 0
    ai_pending = 0
    human_audited = 0
    by_verdict: dict[str, int] = defaultdict(int)
    for paper in papers:
        for claim in paper.claims:
            if is_ai_pending_review(claim):
                ai_pending += 1
                if claim.verdict:
                    by_verdict[str(claim.verdict)] += 1
            elif human_audited_claim(claim):
                human_audited += 1
                by_verdict[str(claim.verdict)] += 1
            elif not is_pending_claim_suggestion(claim):
                unaudited += 1
    return {
        "unaudited": unaudited,
        "ai_pending_review": ai_pending,
        "human_audited": human_audited,
        "per_verdict": dict(by_verdict),
        "claim_count": unaudited + ai_pending + human_audited,
    }


def human_audited_claim(claim: Claim) -> bool:
    return human_audited(claim)


def so_what_text(paper: Paper) -> str:
    for claim in paper.claims:
        if claim.column_name == "So what" and claim.kind == "draft":
            return (claim.text or "").strip()
    reason = normalize_screening(paper.screening).get("relevance_reason") or ""
    return reason.strip()


def completeness_checklist_for(project: Project | None) -> dict[str, list[str]]:
    settings = (project.settings if project and isinstance(project.settings, dict) else {}) or {}
    custom = settings.get("completeness_checklist")
    if isinstance(custom, dict) and custom:
        out: dict[str, list[str]] = {}
        for column, items in DEFAULT_COMPLETENESS_CHECKLIST.items():
            raw = custom.get(column)
            if isinstance(raw, list) and all(isinstance(x, str) for x in raw):
                out[column] = list(raw)
            else:
                out[column] = list(items)
        return out
    return {k: list(v) for k, v in DEFAULT_COMPLETENESS_CHECKLIST.items()}


def create_claim_suggestions(
    paper: Paper,
    items: list[dict],
    *,
    batch_id: str,
    pdf_bytes: bytes | None = None,
) -> tuple[int, list[dict]]:
    """Create pending Grokbot claim suggestions. Returns (created, errors)."""
    created = 0
    errors: list[dict] = []
    paragraph_texts = [p.text for p in paper.paragraphs]
    next_position = max((c.position for c in paper.claims), default=-1) + 1

    for index, item in enumerate(items):
        try:
            column = item.get("column")
            kind = item.get("kind") or "extract"
            text = (item.get("text") or "").strip()
            if column not in COLUMN_NAMES:
                raise GrokbotWriteError(f"column must be one of {COLUMN_NAMES}")
            if kind not in ("extract", "inference"):
                raise GrokbotWriteError('kind must be "extract" or "inference"')
            if not text:
                raise GrokbotWriteError("text is required")
            evidence = item.get("evidence") or []
            cleaned = validate_evidence(paper, evidence if isinstance(evidence, list) else None)
            quote = cleaned[0]["quote"] if cleaned and kind == "extract" else None
            if kind == "extract" and not quote:
                raise GrokbotWriteError("extract suggestions require evidence with an exact quote")
            extracted = ExtractedClaim(
                column=column,
                kind=kind,
                text=text,
                quote=quote,
                rationale=(item.get("reason") or None),
            )
            claim = claim_from_extracted(
                extracted,
                position=next_position + created,
                paragraph_texts=paragraph_texts,
                origin=ORIGIN_GROKBOT_SUGGESTION,
            )
            claim.ai_suggestion = {
                "type": "new_claim",
                "reason": (item.get("reason") or "")[:2000],
                "checklist_item": item.get("checklist_item"),
                "evidence": cleaned,
                "suggested_by": "grokbot",
                "suggested_at": utc_iso_now(),
                "batch_id": batch_id,
            }
            paper.claims.append(claim)
            if pdf_bytes:
                reverify_claim(claim, paper, pdf_bytes, update_support=False)
            created += 1
        except GrokbotWriteError as error:
            errors.append({"index": index, "detail": error.detail})
        except Exception as error:  # noqa: BLE001 — surface per-item failures in bulk
            errors.append({"index": index, "detail": str(error)})
    return created, errors


def undo_claim_suggestions(paper: Paper, batch_id: str) -> list[Claim]:
    removed: list[Claim] = []
    for claim in list(paper.claims):
        if claim.origin != ORIGIN_GROKBOT_SUGGESTION:
            continue
        suggestion = claim.ai_suggestion if isinstance(claim.ai_suggestion, dict) else {}
        if suggestion.get("batch_id") != batch_id:
            continue
        paper.claims.remove(claim)
        removed.append(claim)
    return removed


def accept_new_claim_suggestion(claim: Claim) -> Claim:
    if not is_pending_claim_suggestion(claim):
        raise GrokbotWriteError("Claim is not a pending Grokbot suggestion.", status_code=409)
    suggestion = dict(claim.ai_suggestion or {})
    suggestion["accepted_at"] = utc_iso_now()
    claim.ai_suggestion = suggestion
    claim.origin = ORIGIN_GROKBOT_ACCEPTED
    return claim


def reject_new_claim_suggestion(paper: Paper, claim: Claim) -> Claim:
    if not is_pending_claim_suggestion(claim):
        raise GrokbotWriteError("Claim is not a pending Grokbot suggestion.", status_code=409)
    paper.claims.remove(claim)
    return claim


def set_project_completeness_checklist(
    project: Project, checklist: dict[str, list[str]]
) -> dict[str, list[str]]:
    cleaned: dict[str, list[str]] = {}
    for column in DEFAULT_COMPLETENESS_CHECKLIST:
        raw = checklist.get(column)
        if not isinstance(raw, list) or not all(isinstance(x, str) and x.strip() for x in raw):
            raise GrokbotWriteError(
                f"completeness_checklist.{column} must be a list of non-empty strings."
            )
        cleaned[column] = [x.strip() for x in raw]
    settings = dict(project.settings or {})
    settings["completeness_checklist"] = cleaned
    project.settings = settings
    return cleaned
