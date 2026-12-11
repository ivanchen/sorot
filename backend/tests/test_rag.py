"""Unit tests for Feature 4 (Verified RAG Q&A)."""

from types import SimpleNamespace

from app.rag.chunking import chunk_paragraphs
from app.rag.retrieve import rank_chunks
from app.rag.verify_answer import verify_citations


def test_chunk_paragraphs_respects_budget():
    paras = [
        SimpleNamespace(position=0, page_number=1, text="A" * 600),
        SimpleNamespace(position=1, page_number=1, text="B" * 700),
        SimpleNamespace(position=2, page_number=2, text="C" * 300),
    ]
    chunks = chunk_paragraphs(paras, max_chars=1050)
    assert len(chunks) == 2
    assert chunks[0].paragraph_start == 0
    assert chunks[1].paragraph_end == 2


def test_rank_chunks_and_verify_citations():
    chunks = [
        {"id": 1, "text": "Unrelated topic about weather.", "embedding": [0.0, 1.0]},
        {"id": 2, "text": "Participants improved accuracy by 15 percent.", "embedding": [1.0, 0.0]},
    ]
    ranked = rank_chunks("accuracy participants", chunks, query_embedding=[1.0, 0.0], top_k=1)
    assert ranked[0]["id"] == 2

    checked = verify_citations(
        [{"paper_id": 10, "quote": "Participants improved accuracy by 15 percent."}],
        {10: ["Participants improved accuracy by 15 percent."]},
    )
    assert checked[0]["verification_status"] == "verified"
