"""Ask Claude for evidence-linked notes about one paper.

The model only proposes claims and quotes. Whether a quote really exists in the
paper is decided afterwards by paper_audit.verify, not by the model.
"""

import os
from pathlib import Path
from typing import Literal

import anthropic
from pydantic import BaseModel, Field

from paper_audit.config import settings
from paper_audit.pdf import ParsedParagraph

MAX_OUTPUT_TOKENS = 16000
FALLBACK_BETA_HEADER = "server-side-fallback-2026-07-01"

SYSTEM_PROMPT = """You help a graduate student write the related-work section of a research \
literature review. You read one paper and produce short notes the student will audit against \
the paper text.

Rules:
- Write claims in four columns: Problem, Method, Finding, Limitations. Aim for 1-3 claims per column.
- kind "extract": something the paper states. Give `quote`: an exact, contiguous span copied \
character for character from the paper text below (10-40 words). No ellipses, no paraphrase, \
no stitching of separate sentences. Do not include the [p.N] markers. A program will search for \
the quote; if it is not found, the claim is treated as fabricated.
- kind "inference": your own reading that the paper does not state (for example a missing \
baseline). Set `quote` to null and explain in `rationale` which sections it is derived from.
- Copy numbers exactly. Do not round or convert them.
- Finally add exactly one claim in column "So what" with kind "draft", quote null: one or two \
sentences on how this paper relates to the student's project and what gap remains. If the \
project description is empty, write a fill-in-the-blank template instead.
- Fill title, authors (comma separated) and year from the paper; use "" if unknown."""


class ExtractedClaim(BaseModel):
    column: Literal["Problem", "Method", "Finding", "Limitations", "So what"]
    kind: Literal["extract", "inference", "draft"]
    text: str = Field(description="The note, one or two sentences.")
    quote: str | None = Field(description="Exact span from the paper for kind=extract, else null.")
    rationale: str | None = Field(description="Why, for kind=inference, else null.")


class Extraction(BaseModel):
    title: str
    authors: str
    year: str
    claims: list[ExtractedClaim]


class ExtractionError(RuntimeError):
    pass


def credentials_configured() -> bool:
    """Best-effort check so the UI can warn before the user uploads anything."""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    return (Path.home() / ".config" / "anthropic").exists()


def build_paper_text(paragraphs: list[ParsedParagraph]) -> str:
    return "\n".join(f"[p.{paragraph.page_number}] {paragraph.text}" for paragraph in paragraphs)


def run_extraction(paragraphs: list[ParsedParagraph], project_description: str) -> Extraction:
    client = anthropic.Anthropic()
    user_message = (
        f"<project_description>\n{project_description.strip()}\n</project_description>\n\n"
        f"<paper>\n{build_paper_text(paragraphs)}\n</paper>"
    )
    try:
        response = client.messages.parse(
            model=settings.anthropic_model,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
            output_config={"effort": "high"},
            output_format=Extraction,
            extra_headers={"anthropic-beta": FALLBACK_BETA_HEADER},
            extra_body={"fallbacks": "default"},
        )
    except anthropic.AuthenticationError as error:
        raise ExtractionError(
            "Claude API credentials are invalid. Check ANTHROPIC_API_KEY in .env."
        ) from error
    except anthropic.CredentialsError as error:
        raise ExtractionError(f"Claude API credentials could not be loaded: {error}") from error
    except TypeError as error:
        # The SDK raises TypeError before sending anything when no credentials resolve.
        if "authentication" not in str(error):
            raise
        raise ExtractionError(
            "Claude API credentials are missing. Set ANTHROPIC_API_KEY in .env and restart."
        ) from error
    except anthropic.RateLimitError as error:
        raise ExtractionError("Claude API rate limit reached. Wait a minute and retry.") from error
    except anthropic.APIStatusError as error:
        raise ExtractionError(f"Claude API error {error.status_code}: {error.message}") from error
    except anthropic.APIConnectionError as error:
        raise ExtractionError("Could not reach the Claude API. Check your connection.") from error

    if response.stop_reason == "refusal":
        raise ExtractionError("Claude declined to process this paper.")
    if response.stop_reason == "max_tokens" or response.parsed_output is None:
        raise ExtractionError("Claude's answer was cut off or malformed. Try again.")
    return response.parsed_output
