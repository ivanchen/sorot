"""Hybrid cosine + lexical retrieval for RAG chunks."""

from __future__ import annotations

import math
import re


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{2,}", text.lower()))


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def rank_chunks(
    query: str,
    chunks: list[dict],
    *,
    query_embedding: list[float] | None = None,
    top_k: int = 6,
) -> list[dict]:
    q_toks = _tokens(query)
    scored: list[tuple[float, dict]] = []
    for ch in chunks:
        c_toks = _tokens(ch.get("text", ""))
        lex = (len(q_toks & c_toks) / len(q_toks)) if q_toks else 0.0
        emb = ch.get("embedding")
        vec = cosine_similarity(query_embedding, emb) if (query_embedding and emb) else 0.0
        score = 0.65 * vec + 0.35 * lex if (query_embedding and emb) else lex
        scored.append((score, ch))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [ch for _, ch in scored[:top_k]]
