"""Export audited notes. Only claims the user marked "correct" are exported."""

import csv
import io

from paper_audit.models import COLUMN_NAMES, Claim, Paper
from paper_audit.screening import display_venue, is_discarded, normalize_screening


def _source_label(claim: Claim, paper: Paper) -> str:
    if claim.kind == "extract":
        pages = sorted(
            {paper.paragraphs[segment["paragraph"]].page_number for segment in claim.highlight_segments}
        )
        return "p." + ",".join(str(page) for page in pages) if pages else ""
    if claim.kind == "inference":
        return "inference, author-checked"
    return "own analysis"


def correct_claims_by_column(paper: Paper) -> dict[str, list[Claim]]:
    grouped: dict[str, list[Claim]] = {column: [] for column in COLUMN_NAMES}
    for claim in paper.claims:
        if claim.verdict == "correct":
            grouped.setdefault(claim.column_name, []).append(claim)
    return grouped


def citation_label(paper: Paper) -> str:
    first_author = paper.authors.split(",")[0].strip() if paper.authors else "Unknown"
    return f"{first_author} ({paper.year or 'n.d.'})"


def paper_markdown(paper: Paper) -> str:
    lines = [f"### {paper.title or paper.filename}", ""]
    if paper.authors or paper.year:
        lines += [f"{paper.authors} ({paper.year or 'n.d.'})", ""]
    grouped = correct_claims_by_column(paper)
    for column in COLUMN_NAMES:
        saved = (paper.column_summaries or {}).get(column, "").strip()
        if saved:
            lines.append(f"**{column}**")
            lines.append(f"- {saved}")
            lines.append("")
            continue
        claims = grouped.get(column, [])
        if not claims:
            continue
        lines.append(f"**{column}**")
        for claim in claims:
            source = _source_label(claim, paper)
            lines.append(f"- {claim.text}" + (f" ({source})" if source else ""))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _cell(claims: list[Claim], paper: Paper, separator: str) -> str:
    parts = []
    for claim in claims:
        source = _source_label(claim, paper)
        parts.append(claim.text + (f" ({source})" if source else ""))
    return separator.join(parts)


def _column_export_text(paper: Paper, column: str, claims: list[Claim], separator: str) -> str:
    saved = (paper.column_summaries or {}).get(column, "")
    if saved.strip():
        return saved.strip()
    return _cell(claims, paper, separator)


def exportable_papers(papers: list[Paper]) -> list[Paper]:
    return [paper for paper in papers if not is_discarded(paper.screening)]


def _screening_csv_cells(paper: Paper) -> list[str]:
    s = normalize_screening(paper.screening)
    cats = ", ".join(s["categories"])
    rel = s["relevance"] if s["relevance"] is not None else ""
    return [
        display_venue(s),
        s["venue_trusted"],
        s["peer_reviewed"],
        cats,
        str(rel) if rel != "" else "",
        s.get("relevance_reason") or "",
        s["decision"],
    ]


def review_markdown(papers: list[Paper], project_description: str) -> str:
    lines = ["# Literature review matrix", ""]
    if project_description.strip():
        lines += ["**My project:** " + project_description.strip(), ""]
    header = ["Paper", *COLUMN_NAMES]
    lines.append("| " + " | ".join(header) + " |")
    lines.append("|" + "---|" * len(header))
    for paper in exportable_papers(papers):
        grouped = correct_claims_by_column(paper)
        cells = [f"{paper.title or paper.filename} - {citation_label(paper)}"]
        cells += [
            _column_export_text(paper, column, grouped.get(column, []), "<br>") for column in COLUMN_NAMES
        ]
        lines.append("| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |")
    lines += ["", "## Notes per paper", ""]
    lines += [paper_markdown(paper) for paper in exportable_papers(papers)]
    return "\n".join(lines)


SCREENING_CSV_HEADERS = [
    "venue",
    "venue_trusted",
    "peer_reviewed",
    "categories",
    "relevance",
    "relevance_reason",
    "decision",
]


def review_csv(papers: list[Paper]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["title", "authors", "year", "filename", *SCREENING_CSV_HEADERS, *COLUMN_NAMES]
    )
    for paper in exportable_papers(papers):
        grouped = correct_claims_by_column(paper)
        writer.writerow(
            [paper.title, paper.authors, paper.year, paper.filename]
            + _screening_csv_cells(paper)
            + [_column_export_text(paper, column, grouped.get(column, []), "\n") for column in COLUMN_NAMES]
        )
    return buffer.getvalue()
