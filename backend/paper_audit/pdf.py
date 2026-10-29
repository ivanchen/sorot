"""Turn a PDF into cleaned paragraphs that keep their page numbers."""

from dataclasses import dataclass

import pymupdf

from paper_audit.textclean import clean_text

MIN_PARAGRAPH_CHARACTERS = 3
SEARCH_FLAGS = pymupdf.TEXT_DEHYPHENATE | pymupdf.TEXT_PRESERVE_LIGATURES


@dataclass
class ParsedParagraph:
    page_number: int
    text: str


class PdfParseError(ValueError):
    pass


def parse_pdf(pdf_bytes: bytes) -> list[ParsedParagraph]:
    try:
        document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as error:  # pymupdf raises several internal types for bad input
        raise PdfParseError(f"Could not open PDF: {error}") from error

    paragraphs: list[ParsedParagraph] = []
    with document:
        for page_index, page in enumerate(document):
            # Each block is (x0, y0, x1, y1, text, block_number, block_type); type 0 is text.
            for block in page.get_text("blocks", sort=True):
                if block[6] != 0:
                    continue
                text = clean_text(block[4])
                if len(text) >= MIN_PARAGRAPH_CHARACTERS:
                    paragraphs.append(ParsedParagraph(page_number=page_index + 1, text=text))

    if not paragraphs:
        raise PdfParseError("No text found in PDF (it may be a scanned image without OCR).")
    return paragraphs


def _rect_to_list(rect: pymupdf.Rect) -> list[float]:
    return [float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)]


def _union_rects(rects: list[pymupdf.Rect]) -> pymupdf.Rect | None:
    if not rects:
        return None
    return pymupdf.Rect(
        min(rect.x0 for rect in rects),
        min(rect.y0 for rect in rects),
        max(rect.x1 for rect in rects),
        max(rect.y1 for rect in rects),
    )


def _quote_alnum(text: str) -> str:
    return "".join(character.lower() for character in text if character.isalnum())


def _rect_to_pdf_user_space(page: pymupdf.Page, rect: pymupdf.Rect) -> pymupdf.Rect:
    """MuPDF device rects (top-left origin) → PDF user space (bottom-left origin)."""
    return pymupdf.Rect(rect) * ~page.transformation_matrix


def _append_rect(results: list[dict], page: pymupdf.Page, page_number: int, rect: pymupdf.Rect) -> None:
    pdf_rect = _rect_to_pdf_user_space(page, rect)
    entry = {"page": page_number, "rect": _rect_to_list(pdf_rect)}
    if entry not in results:
        results.append(entry)


def _matched_snippets_by_page(
    paragraph_texts: list[str],
    paragraph_pages: list[int],
    segments: list[dict],
) -> dict[int, list[str]]:
    by_page: dict[int, list[str]] = {}
    for segment in segments:
        paragraph_index = segment["paragraph"]
        page_number = paragraph_pages[paragraph_index]
        snippet = paragraph_texts[paragraph_index][segment["start"] : segment["end"]].strip()
        if snippet and snippet not in by_page.setdefault(page_number, []):
            by_page[page_number].append(snippet)
    return by_page


def _rects_for_word_indices(words_data: list, word_indices: list[int]) -> list[pymupdf.Rect]:
    line_groups: dict[tuple[int, int], list[pymupdf.Rect]] = {}
    for index in word_indices:
        x0, y0, x1, y1, _word, block_no, line_no, _word_no = words_data[index]
        line_groups.setdefault((block_no, line_no), []).append(pymupdf.Rect(x0, y0, x1, y1))
    line_rects: list[pymupdf.Rect] = []
    for rects in line_groups.values():
        united = _union_rects(rects)
        if united:
            line_rects.append(united)
    return line_rects


def _first_exact_token_run(words_data: list, cleaned_quote: str) -> list[pymupdf.Rect]:
    tokens = cleaned_quote.split()
    if not tokens:
        return []
    word_strings = [clean_text(word[4]) for word in words_data]
    run_length = len(tokens)
    for start in range(len(word_strings) - run_length + 1):
        if word_strings[start : start + run_length] == tokens:
            indices = list(range(start, start + run_length))
            return _rects_for_word_indices(words_data, indices)
    return []


def _first_loose_alnum_run(words_data: list, cleaned_quote: str) -> list[pymupdf.Rect]:
    quote_alnum = _quote_alnum(cleaned_quote)
    if not quote_alnum:
        return []

    chars: list[str] = []
    word_index_for_char: list[int] = []
    for word_index, word in enumerate(words_data):
        for character in word[4].lower():
            if character.isalnum():
                chars.append(character)
                word_index_for_char.append(word_index)

    joined = "".join(chars)
    start = joined.find(quote_alnum)
    if start < 0:
        return []

    end = start + len(quote_alnum) - 1
    word_indices = sorted(set(word_index_for_char[start : end + 1]))
    return _rects_for_word_indices(words_data, word_indices)


def _word_rects_for_snippet(page: pymupdf.Page, cleaned_quote: str) -> list[pymupdf.Rect]:
    """Tight boxes from PDF word geometry in native reading order (works in two-column layouts)."""
    words_data = page.get_text("words")
    if not words_data:
        return []
    rects = _first_exact_token_run(words_data, cleaned_quote)
    if rects:
        return rects
    return _first_loose_alnum_run(words_data, cleaned_quote)


def _search_for_quad_rects(page: pymupdf.Page, cleaned_quote: str) -> list[pymupdf.Rect]:
    quads = page.search_for(cleaned_quote, quads=True, flags=SEARCH_FLAGS)
    return [pymupdf.Rect(quad.rect) for quad in quads]


def _rects_for_snippet(page: pymupdf.Page, page_number: int, snippet: str) -> list[dict]:
    cleaned = clean_text(snippet)
    if not cleaned:
        return []

    results: list[dict] = []
    device_rects = _word_rects_for_snippet(page, cleaned)
    if not device_rects:
        device_rects = _search_for_quad_rects(page, cleaned)
    for rect in device_rects:
        _append_rect(results, page, page_number, rect)
    return results


def locate_quote_rects(
    pdf_bytes: bytes,
    quote: str | None,
    *,
    paragraph_texts: list[str] | None = None,
    paragraph_pages: list[int] | None = None,
    segments: list[dict] | None = None,
) -> list[dict]:
    """Find quote bounding boxes in PDF user space (origin bottom-left). Pages are 1-based."""
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    results: list[dict] = []

    snippets_by_page: dict[int, list[str]] | None = None
    if segments and paragraph_texts and paragraph_pages:
        snippets_by_page = _matched_snippets_by_page(paragraph_texts, paragraph_pages, segments)

    fallback_snippet = clean_text(quote) if quote and quote.strip() else ""

    with document:
        for page_index, page in enumerate(document):
            page_number = page_index + 1
            if snippets_by_page is not None:
                snippets = snippets_by_page.get(page_number, [])
            elif fallback_snippet:
                snippets = [fallback_snippet]
            else:
                snippets = []

            for snippet in snippets:
                results.extend(_rects_for_snippet(page, page_number, snippet))

    return results
