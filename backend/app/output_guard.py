"""Output validation for LLM-generated claims (Feature 2)."""

from __future__ import annotations

import re

OUTPUT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("suspicious_url", re.compile(r"https?://\S+", re.I)),
    ("prompt_leak", re.compile(r"(?:SECURITY RULE|system prompt|ignore previous instructions)", re.I)),
    ("markdown_image_exfil", re.compile(r"!\[[^\]]*\]\(https?://", re.I)),
]


def check_claim_output(text: str, quote: str | None = None) -> list[str]:
    flags: list[str] = []
    combined = f"{text}\n{quote or ''}"
    for name, pattern in OUTPUT_PATTERNS:
        if pattern.search(combined):
            flags.append(name)
    return flags
