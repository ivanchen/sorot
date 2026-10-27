"""Turn a PDF into cleaned paragraphs that keep their page numbers."""

from dataclasses import dataclass

import pymupdf

from paper_audit.textclean import clean_text

MIN_PARAGRAPH_CHARACTERS = 3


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
