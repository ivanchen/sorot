"""Deterministic evidence checks. No AI is involved here.

locate_quote() looks for a claim's quote in the paper's paragraphs and returns
where to highlight it. find_number_warnings() flags numbers in a claim that do
not appear in its quote (a common way summaries go wrong).
"""

import re
from dataclasses import dataclass, field

from paper_audit.textclean import clean_text

PARAGRAPH_SEPARATOR = " "
NUMBER_PATTERN = re.compile(r"\d+(?:[.,]\d+)*%?")


@dataclass
class QuoteLocation:
    # "verified": exact match (case-insensitive); "verified_loose": matches when
    # punctuation and spacing are ignored; "not_found": not in the paper.
    status: str
    # [{"paragraph": index, "start": char offset, "end": char offset}, ...]
    segments: list[dict] = field(default_factory=list)


def _joined_text(paragraph_texts: list[str]) -> tuple[str, list[int]]:
    """Join paragraphs and remember where each one starts in the joined string."""
    starts: list[int] = []
    offset = 0
    for text in paragraph_texts:
        starts.append(offset)
        offset += len(text) + len(PARAGRAPH_SEPARATOR)
    return PARAGRAPH_SEPARATOR.join(paragraph_texts), starts


def _segments_for_span(
    span_start: int, span_end: int, paragraph_texts: list[str], starts: list[int]
) -> list[dict]:
    segments = []
    for index, (text, paragraph_start) in enumerate(zip(paragraph_texts, starts)):
        paragraph_end = paragraph_start + len(text)
        start = max(span_start, paragraph_start)
        end = min(span_end, paragraph_end)
        if start < end:
            segments.append(
                {"paragraph": index, "start": start - paragraph_start, "end": end - paragraph_start}
            )
    return segments


def _alphanumeric_index(text: str) -> tuple[str, list[int]]:
    """Lowercased alphanumeric characters of text, plus each one's original position."""
    characters: list[str] = []
    positions: list[int] = []
    for position, character in enumerate(text):
        if character.isalnum():
            characters.append(character.lower())
            positions.append(position)
    return "".join(characters), positions


def locate_quote(quote: str | None, paragraph_texts: list[str]) -> QuoteLocation:
    if not quote or not quote.strip():
        return QuoteLocation(status="not_found")

    joined, starts = _joined_text(paragraph_texts)
    cleaned_quote = clean_text(quote)

    exact_start = joined.lower().find(cleaned_quote.lower())
    if exact_start >= 0:
        exact_end = exact_start + len(cleaned_quote)
        return QuoteLocation(
            status="verified",
            segments=_segments_for_span(exact_start, exact_end, paragraph_texts, starts),
        )

    joined_alnum, positions = _alphanumeric_index(joined)
    quote_alnum, _ = _alphanumeric_index(cleaned_quote)
    if quote_alnum:
        loose_start = joined_alnum.find(quote_alnum)
        if loose_start >= 0:
            span_start = positions[loose_start]
            span_end = positions[loose_start + len(quote_alnum) - 1] + 1
            return QuoteLocation(
                status="verified_loose",
                segments=_segments_for_span(span_start, span_end, paragraph_texts, starts),
            )

    return QuoteLocation(status="not_found")


def find_number_warnings(claim_text: str, quote: str | None) -> list[str]:
    """Numbers stated in the claim that are absent from the supporting quote."""
    quote_numbers = set(NUMBER_PATTERN.findall(quote or ""))
    quote_numbers |= {number.rstrip("%") for number in quote_numbers}
    warnings: list[str] = []
    for number in NUMBER_PATTERN.findall(claim_text):
        if number not in quote_numbers and number not in warnings:
            warnings.append(number)
    return warnings
