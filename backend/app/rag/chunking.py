"""Paragraph-aware chunking for RAG indexing."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TextChunk:
    chunk_index: int
    page_number: int
    paragraph_start: int
    paragraph_end: int
    text: str


def chunk_paragraphs(paragraphs: list, *, max_chars: int = 1200) -> list[TextChunk]:
    chunks: list[TextChunk] = []
    buf: list[str] = []
    start_pos: int | None = None
    end_pos: int = 0
    page_num: int = 1

    for idx, p in enumerate(paragraphs):
        text = (getattr(p, "text", "") or "").strip()
        if not text:
            continue
        pos = getattr(p, "position", idx)
        p_page = getattr(p, "page_number", 1)
        if buf and sum(len(x) for x in buf) + len(text) + 2 > max_chars:
            chunks.append(
                TextChunk(
                    chunk_index=len(chunks),
                    page_number=page_num,
                    paragraph_start=start_pos if start_pos is not None else pos,
                    paragraph_end=end_pos,
                    text="\n\n".join(buf),
                )
            )
            buf = []
            start_pos = None
        if start_pos is None:
            start_pos = pos
            page_num = p_page
        end_pos = pos
        buf.append(text)

    if buf and start_pos is not None:
        chunks.append(
            TextChunk(
                chunk_index=len(chunks),
                page_number=page_num,
                paragraph_start=start_pos,
                paragraph_end=end_pos,
                text="\n\n".join(buf),
            )
        )
    return chunks
