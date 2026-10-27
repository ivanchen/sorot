import io

import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from paper_audit.pdf import PdfParseError, parse_pdf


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
