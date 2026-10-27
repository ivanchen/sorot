"""Ask DeepSeek for evidence-linked notes about one paper.

The model only proposes claims and quotes. Whether a quote really exists in the
paper is decided afterwards by paper_audit.verify, not by the model.

DeepSeek's API is OpenAI-compatible, so we use the openai SDK with DeepSeek's
base URL and JSON output mode, then validate the JSON with Pydantic.
"""

import json
from typing import Literal

import openai
from pydantic import BaseModel, Field, ValidationError

from paper_audit.config import settings
from paper_audit.pdf import ParsedParagraph

MAX_OUTPUT_TOKENS = 8192
MAX_ATTEMPTS = 2
REQUEST_TIMEOUT_SECONDS = 300

OUTPUT_EXAMPLE = {
    "title": "Paper title",
    "authors": "First Author, Second Author",
    "year": "2024",
    "claims": [
        {"column": "Problem", "kind": "extract", "text": "Short note.", "quote": "exact words copied from the paper", "rationale": None},
        {"column": "Limitations", "kind": "inference", "text": "Short note.", "quote": None, "rationale": "Derived from the Evaluation section."},
        {"column": "So what", "kind": "draft", "text": "How this relates to my project.", "quote": None, "rationale": None},
    ],
}

SYSTEM_PROMPT = f"""You help a graduate student write the related-work section of a research \
literature review. You read one paper and produce short notes the student will audit against \
the paper text.

Rules:
- Write claims in four columns: Problem, Method, Finding, Limitations. Aim for 1-3 claims per column.
- kind "extract": something the paper states. Give `quote`: an exact, contiguous span copied \
character for character from the paper text (10-40 words). No ellipses, no paraphrase, no \
stitching of separate sentences. Do not include the [p.N] markers. A program will search for \
the quote; if it is not found, the claim is treated as fabricated.
- kind "inference": your own reading that the paper does not state (for example a missing \
baseline). Set `quote` to null and explain in `rationale` which sections it is derived from.
- Copy numbers exactly. Do not round or convert them.
- Finally add exactly one claim in column "So what" with kind "draft", quote null: one or two \
sentences on how this paper relates to the student's project and what gap remains. If the \
project description is empty, write a fill-in-the-blank template instead.
- Fill title, authors (comma separated) and year from the paper; use "" if unknown.

Answer with one JSON object only, in exactly this shape:
{json.dumps(OUTPUT_EXAMPLE, indent=2)}
`column` must be one of "Problem", "Method", "Finding", "Limitations", "So what". \
`kind` must be one of "extract", "inference", "draft"."""


class ExtractedClaim(BaseModel):
    column: Literal["Problem", "Method", "Finding", "Limitations", "So what"]
    kind: Literal["extract", "inference", "draft"]
    text: str = Field(description="The note, one or two sentences.")
    quote: str | None = Field(default=None, description="Exact span from the paper for kind=extract, else null.")
    rationale: str | None = Field(default=None, description="Why, for kind=inference, else null.")


class Extraction(BaseModel):
    title: str = ""
    authors: str = ""
    year: str = ""
    claims: list[ExtractedClaim]


class ExtractionError(RuntimeError):
    pass


def credentials_configured() -> bool:
    return bool(settings.deepseek_api_key)


def build_paper_text(paragraphs: list[ParsedParagraph]) -> str:
    return "\n".join(f"[p.{paragraph.page_number}] {paragraph.text}" for paragraph in paragraphs)


def _request_json(client: openai.OpenAI, messages: list[dict]) -> tuple[str, str]:
    try:
        response = client.chat.completions.create(
            model=settings.deepseek_model,
            messages=messages,
            response_format={"type": "json_object"},
            max_tokens=MAX_OUTPUT_TOKENS,
            temperature=0,
        )
    except openai.AuthenticationError as error:
        raise ExtractionError("DeepSeek API key is invalid. Check DEEPSEEK_API_KEY in .env.") from error
    except openai.RateLimitError as error:
        raise ExtractionError("DeepSeek rate limit or balance reached. Wait or top up, then retry.") from error
    except openai.APIStatusError as error:
        raise ExtractionError(f"DeepSeek API error {error.status_code}: {error.message}") from error
    except openai.APIConnectionError as error:
        raise ExtractionError("Could not reach the DeepSeek API. Check your connection.") from error
    choice = response.choices[0]
    return choice.message.content or "", choice.finish_reason


def run_extraction(paragraphs: list[ParsedParagraph], project_description: str) -> Extraction:
    if not settings.deepseek_api_key:
        raise ExtractionError("DeepSeek API key is missing. Set DEEPSEEK_API_KEY in .env and restart.")

    client = openai.OpenAI(
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"<project_description>\n{project_description.strip()}\n</project_description>\n\n"
                f"<paper>\n{build_paper_text(paragraphs)}\n</paper>"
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
                return Extraction.model_validate_json(content)
            except ValidationError as error:
                problem = f"The JSON did not match the required shape: {error.errors()[:3]}"
        # Show the model its previous answer and what was wrong, then ask again.
        messages += [
            {"role": "assistant", "content": content},
            {"role": "user", "content": f"{problem} Answer again with one valid JSON object in the required shape. Keep notes short."},
        ]
    raise ExtractionError(f"DeepSeek returned unusable output twice. {problem}")
