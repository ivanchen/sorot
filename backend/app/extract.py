"""Ask DeepSeek for evidence-linked notes about one paper.

The model only proposes claims and quotes. Whether a quote really exists in the
paper is decided afterwards by app.verify, not by the model.

DeepSeek's API is OpenAI-compatible, so we use the openai SDK with DeepSeek's
base URL and JSON output mode, then validate the JSON with Pydantic.

For long papers we pack Abstract / Method / Results / Discussion first (dropping
References and trimming Related Work) so one request stays focused without a
multi-pass merge that would multiply cost. If that still hits the output cap,
we fall back to two column-group calls and merge.

System prompts are user-overridable via app.ai_prompts (defaults live there).
"""

import re
from typing import Literal

import openai
from pydantic import BaseModel, Field, ValidationError

from app.ai_prompts import coerce_message_content, default_extraction_prompt
from app.config import settings
from app.llm_trace import traced_chat_completion
from app.pdf import ParsedParagraph
from app.prompt_guard import harden_system_prompt, sanitize_untrusted_text

MAX_OUTPUT_TOKENS = 8192
MAX_ATTEMPTS = 2
REQUEST_TIMEOUT_SECONDS = 300

# Soft input budget (~25k tokens of English prose). Prefer key sections first.
MAX_PAPER_CHARS = 80_000
# Above this, prefer two column-group passes so Method/Limitations are not starved.
LONG_PAPER_CHARS = 28_000

SECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("abstract", re.compile(r"^\s*(?:\d+[.\s]+)?abstract\b", re.I)),
    ("introduction", re.compile(r"^\s*(?:\d+[.\s]+)?introduction\b", re.I)),
    ("related", re.compile(r"^\s*(?:\d+[.\s]+)?(?:related\s+work|background|prior\s+work)\b", re.I)),
    (
        "method",
        re.compile(
            r"^\s*(?:\d+[.\s]+)?(?:method|methods|methodology|materials\s+and\s+methods|"
            r"approach|design|system|architecture|experiment(?:al)?\s+setup)\b",
            re.I,
        ),
    ),
    (
        "results",
        re.compile(
            r"^\s*(?:\d+[.\s]+)?(?:results?|evaluation|experiments?|findings|"
            r"empirical\s+study|user\s+study)\b",
            re.I,
        ),
    ),
    (
        "discussion",
        re.compile(
            r"^\s*(?:\d+[.\s]+)?(?:discussion|limitations?|threats\s+to\s+validity|"
            r"conclusion|conclusions|future\s+work)\b",
            re.I,
        ),
    ),
    ("references", re.compile(r"^\s*(?:\d+[.\s]+)?(?:references|bibliography|appendix)\b", re.I)),
]

SECTION_PACK_ORDER = (
    "abstract",
    "method",
    "results",
    "discussion",
    "introduction",
    "other",
    "related",
)
SECTION_SOFT_CAPS = {
    "abstract": 6_000,
    "introduction": 10_000,
    "method": 22_000,
    "results": 22_000,
    "discussion": 14_000,
    "related": 4_000,
    "other": 8_000,
    "references": 0,
}

SYSTEM_PROMPT = default_extraction_prompt()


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


def _detect_section(text: str) -> str | None:
    head = text[:120].strip()
    for name, pattern in SECTION_PATTERNS:
        if pattern.search(head):
            return name
    return None


def classify_paragraphs(paragraphs: list[ParsedParagraph]) -> list[tuple[str, ParsedParagraph]]:
    """Assign each paragraph a section label by scanning for heading-like starts."""
    current = "other"
    labeled: list[tuple[str, ParsedParagraph]] = []
    for index, paragraph in enumerate(paragraphs):
        detected = _detect_section(paragraph.text)
        if detected is not None:
            current = detected
        elif index == 0:
            current = "other"
        labeled.append((current, paragraph))
    return labeled


def _truncate_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    newline = cut.rfind("\n")
    if newline >= limit // 2:
        cut = cut[:newline]
    return cut.rstrip() + "\n[…truncated…]"


def build_prioritized_paper_text(paragraphs: list[ParsedParagraph], max_chars: int = MAX_PAPER_CHARS) -> str:
    """Pack Abstract/Method/Results/Discussion first; drop References; trim the rest."""
    buckets: dict[str, list[str]] = {name: [] for name in (*SECTION_PACK_ORDER, "references")}
    for section, paragraph in classify_paragraphs(paragraphs):
        line = f"[p.{paragraph.page_number}] {paragraph.text}"
        buckets.setdefault(section, []).append(line)

    packed_parts: list[str] = []
    used = 0
    for section in SECTION_PACK_ORDER:
        lines = buckets.get(section) or []
        if not lines:
            continue
        block = "\n".join(lines)
        soft_cap = SECTION_SOFT_CAPS.get(section, 8_000)
        remaining = max_chars - used
        if remaining <= 0:
            break
        limit = min(soft_cap, remaining)
        if limit <= 0:
            continue
        block = _truncate_text(block, limit)
        packed_parts.append(block)
        used += len(block) + 1

    if not packed_parts:
        return build_paper_text(paragraphs)
    return "\n".join(packed_parts)


def build_paper_text(paragraphs: list[ParsedParagraph]) -> str:
    return "\n".join(f"[p.{paragraph.page_number}] {paragraph.text}" for paragraph in paragraphs)


def _sanitize_messages(messages: list[dict]) -> list[dict]:
    cleaned = []
    for index, message in enumerate(messages):
        role = message.get("role", "user")
        label = f"messages[{index}]"
        try:
            content = coerce_message_content(message.get("content"), label=label)
        except ValueError as error:
            raise ExtractionError(
                "Invalid AI prompt configuration. Open AI prompts in Settings and reset to default, then retry."
            ) from error
        cleaned.append({"role": role, "content": content})
    return cleaned


def _request_json(
    client: openai.OpenAI, messages: list[dict], *, attempt: int = 1
) -> tuple[str, str]:
    try:
        response = traced_chat_completion(
            client,
            model=settings.deepseek_model,
            messages=_sanitize_messages(messages),
            attempt=attempt,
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


def _user_content(project_description: str, paper_text: str) -> str:
    safe_paper = sanitize_untrusted_text(paper_text) if settings.injection_guard_enabled else paper_text
    return (
        f"<project_description>\n{project_description.strip()}\n</project_description>\n\n"
        f"<paper>\n{safe_paper}\n</paper>"
    )


def _pass_prompt(base_system: str, which: str) -> str:
    if which == "a":
        return (
            f"{base_system}\n\nThis pass: fill title, authors, year, and ONLY claims for columns "
            "Problem and Method (plus no So what yet). Do not emit Finding, Limitations, or So what claims."
        )
    return (
        f"{base_system}\n\nThis pass: emit ONLY claims for columns Finding and Limitations, plus exactly "
        "one So what draft. Do not emit Problem or Method claims. Do not repeat title/authors/year fields "
        "meaningfully — still include them but focus on Finding, Limitations, and So what."
    )


def _extract_once(
    client: openai.OpenAI,
    system_prompt: str,
    project_description: str,
    paper_text: str,
) -> tuple[Extraction | None, str, bool]:
    """Returns (extraction_or_None, problem, truncated_only)."""
    effective_system = (
        harden_system_prompt(system_prompt) if settings.injection_guard_enabled else system_prompt
    )
    messages = [
        {"role": "system", "content": effective_system},
        {"role": "user", "content": _user_content(project_description, paper_text)},
    ]
    problem = ""
    content = ""
    all_length = True
    for attempt in range(1, MAX_ATTEMPTS + 1):
        content, finish_reason = _request_json(client, messages, attempt=attempt)
        if finish_reason == "length":
            problem = "The answer was cut off (too long)."
        else:
            all_length = False
            try:
                return Extraction.model_validate_json(content), "", False
            except ValidationError as error:
                problem = f"The JSON did not match the required shape: {error.errors()[:3]}"
        messages += [
            {"role": "assistant", "content": content},
            {
                "role": "user",
                "content": f"{problem} Answer again with one valid JSON object in the required shape. Keep notes short.",
            },
        ]
    return None, problem, all_length


def _merge_extractions(pass_a: Extraction, pass_b: Extraction) -> Extraction:
    allowed_a = {"Problem", "Method"}
    allowed_b = {"Finding", "Limitations", "So what"}
    claims = [claim for claim in pass_a.claims if claim.column in allowed_a]
    claims += [claim for claim in pass_b.claims if claim.column in allowed_b]
    return Extraction(
        title=pass_a.title or pass_b.title,
        authors=pass_a.authors or pass_b.authors,
        year=pass_a.year or pass_b.year,
        claims=claims,
    )


def _two_pass_extraction(
    client: openai.OpenAI,
    project_description: str,
    paper_text: str,
    system: str,
) -> Extraction:
    pass_a, problem_a, _ = _extract_once(
        client, _pass_prompt(system, "a"), project_description, paper_text
    )
    if pass_a is None:
        raise ExtractionError(f"DeepSeek returned unusable output twice. {problem_a}")
    pass_b, problem_b, _ = _extract_once(
        client, _pass_prompt(system, "b"), project_description, paper_text
    )
    if pass_b is None:
        raise ExtractionError(f"DeepSeek returned unusable output twice. {problem_b}")
    return _merge_extractions(pass_a, pass_b)


def run_extraction(
    paragraphs: list[ParsedParagraph],
    project_description: str,
    *,
    system_prompt: str | None = None,
) -> Extraction:
    if not settings.deepseek_api_key:
        raise ExtractionError("DeepSeek API key is missing. Set DEEPSEEK_API_KEY in .env and restart.")

    client = openai.OpenAI(
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    system = system_prompt if isinstance(system_prompt, str) and system_prompt.strip() else SYSTEM_PROMPT
    full_len = sum(len(paragraph.text) for paragraph in paragraphs)
    paper_text = build_prioritized_paper_text(paragraphs)

    if full_len >= LONG_PAPER_CHARS:
        return _two_pass_extraction(client, project_description, paper_text, system)

    extraction, problem, truncated_only = _extract_once(
        client, system, project_description, paper_text
    )
    if extraction is not None:
        return extraction
    if truncated_only:
        return _two_pass_extraction(client, project_description, paper_text, system)
    raise ExtractionError(f"DeepSeek returned unusable output twice. {problem}")
