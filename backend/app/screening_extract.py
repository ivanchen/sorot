"""DeepSeek suggests venue, trust flags, categories, and relevance from paper text."""

import json
import logging
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app.extract import (
    ExtractionError,
    _request_json,
    build_paper_text,
    credentials_configured,
)
from app.ai_prompts import default_screening_prompt
from app.config import settings
from app.pdf import ParsedParagraph
from app.screening import (
    CATEGORY_IDS,
    RELEVANCE_REASON_MAX,
    VENUE_IDS,
    apply_relevance_result,
    blank_screening,
    defaults_for_venue,
    normalize_screening,
)

import openai

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 2
REQUEST_TIMEOUT_SECONDS = 120
MAX_PAPER_CHARS = 14_000

VENUE_ID_LITERAL = Literal[
    "ieee_vis",
    "ieee_tvcg",
    "eurovis",
    "ieee_pacificvis",
    "beliv",
    "ieee_cga",
    "infovis_journal",
    "gd",
    "ldav",
    "topoinvis",
    "vizsec",
    "vissoft",
    "vds",
    "vis_x_vision",
    "vis_x_ai",
    "acm_chi",
    "other",
    "",
]

CATEGORY_LITERAL = Literal[
    "domain",
    "technique",
    "data",
    "metric",
    "task",
    "methodology",
    "perception",
    "similar_studies",
]

OUTPUT_EXAMPLE = {
    "venue": "ieee_vis",
    "venue_other": "",
    "venue_trusted": "yes",
    "peer_reviewed": "yes",
    "categories": ["technique", "task"],
    "relevance": 3,
    "relevance_reason": "This informs the study's task design by comparing the same ranking task.",
    "relevance_basis": "task",
}


SYSTEM_PROMPT = default_screening_prompt()


class ScreeningSuggestion(BaseModel):
    venue: VENUE_ID_LITERAL = ""
    venue_other: str = ""
    venue_trusted: Literal["yes", "no", "ask_staff", ""] = ""
    peer_reviewed: Literal["yes", "no", ""] = ""
    categories: list[CATEGORY_LITERAL] = Field(default_factory=list)
    relevance: Literal[0, 1, 2, 3]
    relevance_reason: str
    relevance_basis: Literal[
        "method", "measure", "task", "encoding", "population", "theory", "context", "none"
    ]


def _truncate_paper_text(paragraphs: list[ParsedParagraph]) -> str:
    text = build_paper_text(paragraphs)
    if len(text) <= MAX_PAPER_CHARS:
        return text
    return text[:MAX_PAPER_CHARS] + "\n… [truncated]"


def run_screening_suggestion(
    paragraphs: list[ParsedParagraph],
    project_description: str,
    *,
    system_prompt: str | None = None,
) -> ScreeningSuggestion:
    if not credentials_configured():
        raise ExtractionError("DeepSeek API key is missing. Set DEEPSEEK_API_KEY in .env and restart.")

    client = openai.OpenAI(
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    messages = [
        {"role": "system", "content": system_prompt or SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"<project_description>\n{project_description.strip()}\n</project_description>\n\n"
                f"<paper>\n{_truncate_paper_text(paragraphs)}\n</paper>"
            ),
        },
    ]

    problem = ""
    for _ in range(MAX_ATTEMPTS):
        content, finish_reason = _request_json(client, messages)
        if finish_reason == "length":
            problem = "The answer was cut off (too long)."
        else:
            try:
                return ScreeningSuggestion.model_validate_json(content)
            except ValidationError as error:
                problem = f"The JSON did not match the required shape: {error.errors()[:3]}"
        messages += [
            {"role": "assistant", "content": content},
            {
                "role": "user",
                "content": f"{problem} Answer again with one valid JSON object in the required shape.",
            },
        ]
    raise ExtractionError(f"DeepSeek returned unusable screening output twice. {problem}")


def screening_from_ai(
    suggestion: ScreeningSuggestion,
    existing: dict | None = None,
    *,
    previous_scored_at: str | None = None,
    preserve_manual_relevance: bool = False,
    preserve_manual_reason: bool = False,
) -> dict[str, object]:
    """Map model output to stored screening; preserve student decision."""
    prior = normalize_screening(existing)
    venue = suggestion.venue or ""
    if venue not in VENUE_IDS and venue != "other":
        venue = "other" if suggestion.venue_other.strip() else ""
    merged = blank_screening()
    merged.update(
        {
            key: prior[key]
            for key in (
                "relevance",
                "relevance_reason",
                "relevance_basis",
                "relevance_rubric_version",
                "relevance_scored_at",
                "relevance_history",
                "relevance_suggestion",
                "relevance_source",
                "relevance_reason_source",
                "ai_suggestion",
            )
        }
    )
    merged["ai_filled"] = prior["ai_filled"]
    merged["ai_note"] = prior["ai_note"]
    merged["decision"] = prior.get("decision") or ""
    merged["venue"] = venue
    merged["venue_other"] = (suggestion.venue_other or "")[:512]
    merged["venue_trusted"] = suggestion.venue_trusted or ""
    merged["peer_reviewed"] = suggestion.peer_reviewed or ""
    merged["categories"] = [c for c in suggestion.categories if c in CATEGORY_IDS]
    reason = suggestion.relevance_reason[:RELEVANCE_REASON_MAX]
    scored_at = datetime.now(timezone.utc).isoformat()
    merged = apply_relevance_result(
        merged,
        relevance=suggestion.relevance,
        reason=reason,
        basis=suggestion.relevance_basis,
        scored_at=scored_at,
        previous_scored_at=previous_scored_at,
        preserve_manual_relevance=preserve_manual_relevance,
        preserve_manual_reason=preserve_manual_reason,
    )
    if not merged["venue_trusted"] and merged["venue"]:
        vt, _ = defaults_for_venue(merged["venue"])
        merged["venue_trusted"] = vt
    if not merged["peer_reviewed"] and merged["venue"]:
        _, pr = defaults_for_venue(merged["venue"])
        merged["peer_reviewed"] = pr
    merged["ai_filled"] = True
    merged["ai_note"] = reason
    return normalize_screening(merged)


def suggest_screening_or_blank(
    paragraphs: list[ParsedParagraph],
    project_description: str,
    existing: dict | None = None,
    *,
    system_prompt: str | None = None,
) -> dict:
    if not credentials_configured():
        return normalize_screening(existing)
    try:
        suggestion = run_screening_suggestion(
            paragraphs, project_description, system_prompt=system_prompt
        )
        return screening_from_ai(suggestion, existing)
    except Exception:
        # Keep uploads usable if screening AI fails (validation, network, mapping bugs).
        logger.exception("Screening suggestion failed; saving paper with blank screening")
        return normalize_screening(existing)
