"""Pydantic input schemas for MCP tools, aligned with /api/grokbot/v1."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class EvidenceItem(BaseModel):
    paragraph: int
    page: int
    quote: str


class ScreeningSuggestionInput(BaseModel):
    decision: Literal["core", "supporting", "discard"]
    relevance: int = Field(ge=0, le=3)
    confidence: Literal["high", "medium", "low"] = "medium"
    reason: str = ""
    evidence: list[EvidenceItem] = Field(default_factory=list)
    signals: dict | None = None
    column_flag: str | None = None
