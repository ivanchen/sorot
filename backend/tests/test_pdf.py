import io

import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from paper_audit.pdf import PdfParseError, locate_quote_rects, parse_pdf


def make_pdf(pages: list[list[str]]) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    for lines in pages:
        text = pdf.beginText(72, 720)
        for line in lines:
            text.textLine(line)
        pdf.drawText(text)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def make_two_column_pdf(left_lines: list[str], right_lines: list[str]) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    y_left = 720
    for line in left_lines:
        pdf.drawString(72, y_left, line)
        y_left -= 14
    y_right = 720
    for line in right_lines:
        pdf.drawString(320, y_right, line)
        y_right -= 14
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def test_parse_pdf_keeps_page_numbers_and_joins_line_breaks():
    pdf_bytes = make_pdf([
        ["Abstract. We present a new evalu-", "ation method for rankings."],
        ["Results. We ran a study with 8 participants."],
    ])
    paragraphs = parse_pdf(pdf_bytes)
    assert [paragraph.page_number for paragraph in paragraphs] == [1, 2]
    assert "new evalu-ation method for rankings." in paragraphs[0].text
    assert paragraphs[1].text == "Results. We ran a study with 8 participants."


def test_parse_pdf_rejects_garbage():
    with pytest.raises(PdfParseError):
        parse_pdf(b"not a pdf")


def test_parse_pdf_rejects_pdf_without_text():
    with pytest.raises(PdfParseError):
        parse_pdf(make_pdf([[]]))


def test_locate_quote_rects_finds_exact_quote():
    pdf_bytes = make_pdf([["Introduction. Ranked lists hide how attributes combine."]])
    rects = locate_quote_rects(pdf_bytes, "Ranked lists hide how attributes combine")
    assert len(rects) >= 1
    assert rects[0]["page"] == 1
    x0, y0, x1, y1 = rects[0]["rect"]
    assert x1 > x0 and y1 > y0


def test_word_rects_are_tighter_than_full_line_search():
    pdf_bytes = make_pdf([["AAAA BBBB TargetPhraseOnly CCCC DDDD"]])
    rects = locate_quote_rects(pdf_bytes, "TargetPhraseOnly")
    assert rects
    width = rects[0]["rect"][2] - rects[0]["rect"][0]
    assert width < 150


def test_locate_quote_rects_uses_pdf_user_space():
    """ReportLab draws at y≈720 (near top); stored rects must use bottom-left PDF space (large y)."""
    pdf_bytes = make_pdf([["TopLineUniquePhrase for coordinate test."]])
    rects = locate_quote_rects(pdf_bytes, "TopLineUniquePhrase")
    assert rects
    y_values = [rects[0]["rect"][1], rects[0]["rect"][3]]
    assert max(y_values) > 400
    assert min(y_values) > 100


def test_locate_quote_rects_loose_punctuation():
    pdf_bytes = make_pdf([["We ran a qualitative study with 8 participants today."]])
    rects = locate_quote_rects(pdf_bytes, "qualitative study with 8 participants.")
    assert len(rects) >= 1
    assert rects[0]["page"] == 1


def test_two_column_quote_stays_in_left_column():
    quote = "TargetQuoteAlpha spans two lines in the left"
    pdf_bytes = make_two_column_pdf(
        [
            "Filler at top of left column.",
            "TargetQuoteAlpha spans two",
            "lines in the left column end.",
        ],
        [
            "Right column noise While this",
            "would interleave under sort=True.",
            "More right column distraction.",
        ],
    )
    rects = locate_quote_rects(pdf_bytes, quote)
    assert rects
    assert all(item["page"] == 1 for item in rects)
    for item in rects:
        x0, _y0, x1, _y1 = item["rect"]
        assert x1 < 280, "highlight must not spill into the right column"


def test_highlights_do_not_merge_across_blocks():
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    pdf.drawString(72, 720, "UniqueBlockPhraseOne appears here.")
    pdf.drawString(72, 500, "UniqueBlockPhraseTwo on another block.")
    pdf.showPage()
    pdf.save()
    pdf_bytes = buffer.getvalue()
    rects = locate_quote_rects(pdf_bytes, "UniqueBlockPhraseOne")
    assert rects
    width = rects[0]["rect"][2] - rects[0]["rect"][0]
    assert width < 200


def test_locate_quote_rects_uses_verified_page_not_first_match():
    pdf_bytes = make_pdf([
        ["Ranked lists hide how attributes combine."],
        ["Later. Ranked lists hide how attributes combine."],
    ])
    rects = locate_quote_rects(
        pdf_bytes,
        "Ranked lists hide how attributes combine",
        paragraph_texts=["intro", "Later. Ranked lists hide how attributes combine."],
        paragraph_pages=[1, 2],
        segments=[{"paragraph": 1, "start": 7, "end": 48}],
    )
    assert rects
    assert all(item["page"] == 2 for item in rects)
