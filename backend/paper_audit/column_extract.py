"""Re-ask DeepSeek for notes in a single audit column."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from paper_audit.extract import (
    ExtractionError,
    ExtractedClaim,
    _request_json,
    build_paper_text,
    credentials_configured,
)
from paper_audit.ai_prompts import system_prompt_for
from paper_audit.config import settings
from paper_audit.models import COLUMN_NAMES, Claim
from paper_audit.pdf import ParsedParagraph

import openai

MAX_ATTEMPTS = 2
REQUEST_TIMEOUT_SECONDS = 300
MAX_PAPER_CHARS = 14_000

ColumnName = Literal["Problem", "Method", "Finding", "Limitations", "So what"]


def _truncate_paper_text(paragraphs: list[ParsedParagraph]) -> str:
    text = build_paper_text(paragraphs)
    if len(text) <= MAX_PAPER_CHARS:
        return text
    return text[:MAX_PAPER_CHARS] + "\n… [truncated]"


def _existing_block(claims: list[Claim], column: str) -> str:
    lines = []
    for claim in claims:
        if claim.column_name != column:
            continue
        verdict = claim.verdict or "pending"
        lines.append(f"- id={claim.id} ({claim.kind}, {verdict}): {claim.text.strip()}")
        if claim.quote:
            lines.append(f'  quote: "{claim.quote}"')
    return "\n".join(lines) or "(none yet)"


def _system_prompt(column: str, prompt_overrides: dict | None = None) -> str:
    return system_prompt_for(prompt_overrides, "column_refresh", column=column)


class ClaimReviewAction(BaseModel):
    id: int
    action: Literal["keep", "drop"]


class ColumnRefreshResult(BaseModel):
    reviews: list[ClaimReviewAction] = Field(default_factory=list)
    claims: list[ExtractedClaim] = Field(default_factory=list)


@dataclass(frozen=True)
class ColumnRefreshOutput:
    reviews: list[ClaimReviewAction]
    claims: list[ExtractedClaim]


def _filter_claims_for_column(claims: list[ExtractedClaim], column: str) -> list[ExtractedClaim]:
    out = [c for c in claims if c.column == column]
    if column == "So what":
        return [c for c in out if c.kind == "draft"][:1]
    return [c for c in out if c.kind != "draft"][:3]


def run_column_refresh(
    paragraphs: list[ParsedParagraph],
    project_description: str,
    column: str,
    paper_claims: list[Claim],
    *,
    prompt_overrides: dict | None = None,
    system_prompt: str | None = None,
) -> ColumnRefreshOutput:
    if column not in COLUMN_NAMES:
        raise ExtractionError(f"Unknown column: {column}")
    if not credentials_configured():
        raise ExtractionError("DeepSeek API key is missing. Set DEEPSEEK_API_KEY in .env and restart.")

    client = openai.OpenAI(
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    messages = [
        {
            "role": "system",
            "content": system_prompt or _system_prompt(column, prompt_overrides),
        },
        {
            "role": "user",
            "content": (
                f"<project_description>\n{project_description.strip()}\n</project_description>\n\n"
                f"<existing_notes column=\"{column}\">\n{_existing_block(paper_claims, column)}\n</existing_notes>\n\n"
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
                parsed = ColumnRefreshResult.model_validate_json(content)
            except ValidationError as error:
                problem = f"The JSON did not match the required shape: {error.errors()[:3]}"
            else:
                out = _filter_claims_for_column(parsed.claims, column)
                return ColumnRefreshOutput(reviews=list(parsed.reviews), claims=out)
        messages += [
            {"role": "assistant", "content": content},
            {
                "role": "user",
                "content": f"{problem} Answer again with one valid JSON object.",
            },
        ]
    raise ExtractionError(f"DeepSeek returned unusable output twice. {problem}")
