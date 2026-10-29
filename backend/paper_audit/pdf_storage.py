"""On-disk storage for uploaded PDFs (one file per paper id)."""

from pathlib import Path

from paper_audit.config import PROJECT_ROOT

PDF_DIR = PROJECT_ROOT / "data" / "pdfs"


def pdf_path(paper_id: int) -> Path:
    return PDF_DIR / f"{paper_id}.pdf"


def save_pdf(paper_id: int, pdf_bytes: bytes) -> None:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path(paper_id).write_bytes(pdf_bytes)


def read_pdf(paper_id: int) -> bytes:
    path = pdf_path(paper_id)
    if not path.is_file():
        raise FileNotFoundError(paper_id)
    return path.read_bytes()


def has_pdf(paper_id: int) -> bool:
    return pdf_path(paper_id).is_file()


def delete_pdf(paper_id: int) -> None:
    path = pdf_path(paper_id)
    if path.is_file():
        path.unlink()
