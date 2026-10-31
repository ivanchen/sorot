"""Export audited notes.

By default, human-marked Correct notes export unmarked, and bulk-accepted Correct
notes are included with a [bulk-accepted] label so they never look human-verified.
Unaudited notes are omitted unless include_unaudited is set. Pass exclude_bulk to
drop bulk-accepted rows entirely. Discarded papers (screening) are always omitted.
"""

import csv
import io
import re
import unicodedata

from app.models import COLUMN_NAMES, Claim, Paper
from app.screening import display_venue, is_discarded, normalize_screening


def _source_label(claim: Claim, paper: Paper) -> str:
    if claim.kind == "extract":
        pages = sorted(
            {paper.paragraphs[segment["paragraph"]].page_number for segment in claim.highlight_segments}
        )
        return "p." + ",".join(str(page) for page in pages) if pages else ""
    if claim.kind == "inference":
        return "inference, author-checked"
    return "own analysis"


def _trust_label(claim: Claim) -> str:
    if claim.verdict is None:
        return "unaudited"
    if claim.verdict_source == "bulk":
        return "bulk-accepted"
    return ""


def _format_claim_line(claim: Claim, paper: Paper, *, with_trust: bool) -> str:
    source = _source_label(claim, paper)
    text = claim.text + (f" ({source})" if source else "")
    if with_trust:
        trust = _trust_label(claim)
        if trust:
            text += f" [{trust}]"
    return text


def claims_for_export(
    paper: Paper,
    *,
    exclude_bulk: bool = False,
    include_unaudited: bool = False,
) -> dict[str, list[Claim]]:
    grouped: dict[str, list[Claim]] = {column: [] for column in COLUMN_NAMES}
    for claim in paper.claims:
        if claim.verdict_source == "grokbot":
            # AI-pending suggestions are not human-verified export rows.
            if include_unaudited:
                grouped.setdefault(claim.column_name, []).append(claim)
            continue
        if claim.verdict == "correct":
            if exclude_bulk and claim.verdict_source == "bulk":
                continue
            grouped.setdefault(claim.column_name, []).append(claim)
        elif include_unaudited and claim.verdict is None:
            grouped.setdefault(claim.column_name, []).append(claim)
    return grouped


def correct_claims_by_column(paper: Paper) -> dict[str, list[Claim]]:
    """Backward-compatible helper: Correct notes including bulk-accepted."""
    return claims_for_export(paper, exclude_bulk=False, include_unaudited=False)


def citation_label(paper: Paper) -> str:
    first_author = paper.authors.split(",")[0].strip() if paper.authors else "Unknown"
    return f"{first_author} ({paper.year or 'n.d.'})"


def _use_saved_summary(
    paper: Paper,
    column: str,
    claims: list[Claim],
    *,
    exclude_bulk: bool,
    include_unaudited: bool,
) -> bool:
    """Saved summaries are user-written; skip them when export needs trust labels."""
    saved = (paper.column_summaries or {}).get(column, "").strip()
    if not saved:
        return False
    if include_unaudited or exclude_bulk:
        return False
    if any(claim.verdict_source == "bulk" for claim in claims):
        return False
    return True


def paper_markdown(
    paper: Paper,
    *,
    exclude_bulk: bool = False,
    include_unaudited: bool = False,
) -> str:
    lines = [f"### {paper.title or paper.filename}", ""]
    if paper.authors or paper.year:
        lines += [f"{paper.authors} ({paper.year or 'n.d.'})", ""]
    if paper.closeness_pct is not None or paper.closeness_rationale or paper.review_rank is not None:
        bits = []
        if paper.review_rank is not None:
            bits.append(f"rank {paper.review_rank}")
        if paper.closeness_pct is not None:
            bits.append(f"closeness {paper.closeness_pct}%")
        if bits:
            lines.append(f"*{' · '.join(bits)}*")
            lines.append("")
        if paper.closeness_rationale:
            lines.append(f"**Closeness rationale:** {paper.closeness_rationale.strip()}")
            lines.append("")
    grouped = claims_for_export(
        paper, exclude_bulk=exclude_bulk, include_unaudited=include_unaudited
    )
    for column in COLUMN_NAMES:
        claims = grouped.get(column, [])
        if _use_saved_summary(
            paper, column, claims, exclude_bulk=exclude_bulk, include_unaudited=include_unaudited
        ):
            lines.append(f"**{column}**")
            lines.append(f"- {(paper.column_summaries or {}).get(column, '').strip()}")
            lines.append("")
            continue
        if not claims:
            continue
        lines.append(f"**{column}**")
        for claim in claims:
            lines.append(f"- {_format_claim_line(claim, paper, with_trust=True)}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _cell(claims: list[Claim], paper: Paper, separator: str) -> str:
    return separator.join(_format_claim_line(claim, paper, with_trust=True) for claim in claims)


def _column_export_text(
    paper: Paper,
    column: str,
    claims: list[Claim],
    separator: str,
    *,
    exclude_bulk: bool,
    include_unaudited: bool,
) -> str:
    if _use_saved_summary(
        paper, column, claims, exclude_bulk=exclude_bulk, include_unaudited=include_unaudited
    ):
        return (paper.column_summaries or {}).get(column, "").strip()
    return _cell(claims, paper, separator)


def exportable_papers(papers: list[Paper]) -> list[Paper]:
    active = [
        paper
        for paper in papers
        if paper.bib_selected and not is_discarded(paper.screening)
    ]

    def sort_key(paper: Paper) -> tuple:
        rank = paper.review_rank
        if rank is None:
            return (1, paper.id)
        return (0, rank, paper.id)

    return sorted(active, key=sort_key)


def _bibtex_escape(value: str) -> str:
    escaped = []
    replacements = {
        "\\": r"\textbackslash{}",
        "{": r"\{",
        "}": r"\}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
    }
    for character in value:
        escaped.append(replacements.get(character, character))
    return "".join(escaped)


def _bibtex_key(paper: Paper) -> str:
    first_author = (paper.authors.split(",")[0] if paper.authors else "").strip()
    author_key = first_author.split()[-1] if first_author else "unknown"
    title_words = re.findall(r"[A-Za-z0-9]+", unicodedata.normalize("NFKD", paper.title))
    title_key = next((word for word in title_words if word.lower() not in {"a", "an", "the"}), "paper")
    raw_key = f"{author_key}{paper.year or 'nd'}{title_key}".lower()
    return re.sub(r"[^a-z0-9:_-]", "", unicodedata.normalize("NFKD", raw_key).encode("ascii", "ignore").decode()) or f"paper{paper.id}"


def bibliography_bib(papers: list[Paper]) -> str:
    entries = []
    used_keys: set[str] = set()
    for paper in exportable_papers(papers):
        key_base = _bibtex_key(paper)
        key = key_base
        suffix = 2
        while key in used_keys:
            key = f"{key_base}{suffix}"
            suffix += 1
        used_keys.add(key)

        authors = paper.authors.strip() or "Unknown"
        if " and " not in authors:
            authors = " and ".join(author.strip() for author in authors.split(",") if author.strip())
        fields = [
            f"  author = {{{_bibtex_escape(authors)}}}",
            f"  title = {{{_bibtex_escape(paper.title or paper.filename)}}}",
        ]
        if paper.year.strip():
            fields.append(f"  year = {{{_bibtex_escape(paper.year.strip())}}}")
        entries.append("@misc{" + key + ",\n" + ",\n".join(fields) + "\n}")
    return "\n\n".join(entries) + ("\n" if entries else "")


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
        "" if paper.review_rank is None else str(paper.review_rank),
        "" if paper.closeness_pct is None else str(paper.closeness_pct),
        paper.closeness_rationale or "",
    ]


SCREENING_CSV_HEADERS = [
    "venue",
    "venue_trusted",
    "peer_reviewed",
    "categories",
    "relevance",
    "relevance_reason",
    "decision",
    "review_rank",
    "closeness_pct",
    "closeness_rationale",
]


def review_markdown(
    papers: list[Paper],
    project_description: str,
    *,
    exclude_bulk: bool = False,
    include_unaudited: bool = False,
) -> str:
    lines = ["# Literature review matrix", ""]
    if project_description.strip():
        lines += ["**My project:** " + project_description.strip(), ""]
    note_bits = []
    if not exclude_bulk:
        note_bits.append("bulk-accepted Correct notes are tagged `[bulk-accepted]`")
    else:
        note_bits.append("bulk-accepted notes are excluded")
    if include_unaudited:
        note_bits.append("unaudited notes are tagged `[unaudited]`")
    lines += ["**Export note:** " + "; ".join(note_bits) + ".", ""]
    header = ["Paper", *COLUMN_NAMES]
    lines.append("| " + " | ".join(header) + " |")
    lines.append("|" + "---|" * len(header))
    for paper in exportable_papers(papers):
        grouped = claims_for_export(
            paper, exclude_bulk=exclude_bulk, include_unaudited=include_unaudited
        )
        cells = [f"{paper.title or paper.filename} - {citation_label(paper)}"]
        cells += [
            _column_export_text(
                paper,
                column,
                grouped.get(column, []),
                "<br>",
                exclude_bulk=exclude_bulk,
                include_unaudited=include_unaudited,
            )
            for column in COLUMN_NAMES
        ]
        lines.append("| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |")
    lines += ["", "## Notes per paper", ""]
    lines += [
        paper_markdown(paper, exclude_bulk=exclude_bulk, include_unaudited=include_unaudited)
        for paper in exportable_papers(papers)
    ]
    return "\n".join(lines)


def review_csv(
    papers: list[Paper],
    *,
    exclude_bulk: bool = False,
    include_unaudited: bool = False,
) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["title", "authors", "year", "filename", *SCREENING_CSV_HEADERS, *COLUMN_NAMES]
    )
    for paper in exportable_papers(papers):
        grouped = claims_for_export(
            paper, exclude_bulk=exclude_bulk, include_unaudited=include_unaudited
        )
        writer.writerow(
            [paper.title, paper.authors, paper.year, paper.filename]
            + _screening_csv_cells(paper)
            + [
                _column_export_text(
                    paper,
                    column,
                    grouped.get(column, []),
                    "\n",
                    exclude_bulk=exclude_bulk,
                    include_unaudited=include_unaudited,
                )
                for column in COLUMN_NAMES
            ]
        )
    return buffer.getvalue()
