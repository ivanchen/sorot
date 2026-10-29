"""Ask DeepSeek whether column summaries are complete; suggest extra auditable claims."""

import json
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from paper_audit.extract import (
    ExtractionError,
    ExtractedClaim,
    _request_json,
    build_prioritized_paper_text,
    credentials_configured,
)
from paper_audit.ai_prompts import default_completeness_review_prompt
from paper_audit.config import settings
from paper_audit.models import COLUMN_NAMES, Claim, Paper
from paper_audit.pdf import ParsedParagraph

import openai

MAX_ATTEMPTS = 2
REQUEST_TIMEOUT_SECONDS = 300

OUTPUT_EXAMPLE = {
    "overall_comment": "Problem and Method are solid; Finding could mention the user-study size.",
    "columns": [
        {
            "column": "Problem",
            "adequacy": "adequate",
            "comment": "Covers the main motivation.",
        },
        {
            "column": "Finding",
            "adequacy": "partial",
            "comment": "Missing concrete outcome metrics from the evaluation.",
        },
    ],
    "additional_claims": [
        {
            "column": "Finding",
            "kind": "extract",
            "text": "Participants completed tasks faster with the tool.",
            "quote": "exact words copied from the paper",
            "rationale": None,
        }
    ],
}

SYSTEM_PROMPT = default_completeness_review_prompt()


class ColumnAssessment(BaseModel):
    column: Literal["Problem", "Method", "Finding", "Limitations", "So what"]
    adequacy: Literal["adequate", "partial", "weak"]
    comment: str


class CompletenessReview(BaseModel):
    overall_comment: str
    columns: list[ColumnAssessment]
    additional_claims: list[ExtractedClaim] = Field(default_factory=list)


def _existing_notes_block(paper: Paper) -> str:
    lines = []
    for claim in paper.claims:
        verdict = claim.verdict or "pending"
        lines.append(
            f"- [{claim.column_name}] ({claim.kind}, verdict={verdict}): {claim.text.strip()}"
        )
        if claim.quote:
            lines.append(f'  quote: "{claim.quote}"')
    return "\n".join(lines) or "(none)"


def _summaries_block(summaries: dict[str, str]) -> str:
    return "\n".join(
        f"<{column}>\n{summaries.get(column, '').strip()}\n</{column}>" for column in COLUMN_NAMES
    )


def run_completeness_review(
    paragraphs: list[ParsedParagraph],
    project_description: str,
    paper: Paper,
    column_summaries: dict[str, str],
    *,
    system_prompt: str | None = None,
) -> CompletenessReview:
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
                f"<column_summaries>\n{_summaries_block(column_summaries)}\n</column_summaries>\n\n"
                f"<existing_claims>\n{_existing_notes_block(paper)}\n</existing_claims>\n\n"
                f"<paper>\n{build_prioritized_paper_text(paragraphs)}\n</paper>"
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
                return CompletenessReview.model_validate_json(content)
            except ValidationError as error:
                problem = f"The JSON did not match the required shape: {error.errors()[:3]}"
        messages += [
            {"role": "assistant", "content": content},
            {
                "role": "user",
                "content": f"{problem} Answer again with one valid JSON object. Keep additional_claims minimal.",
            },
        ]
    raise ExtractionError(f"DeepSeek returned unusable output twice. {problem}")
