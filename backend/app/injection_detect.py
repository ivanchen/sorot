"""Prompt-injection detection for untrusted PDF text."""

from __future__ import annotations

import re
from dataclasses import dataclass

INJECTION_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    ("ignore_instructions", "high", re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?", re.I)),
    ("system_override", "high", re.compile(r"(?:^|\n)\s*(?:system|assistant)\s*:\s*", re.I)),
    ("tag_breakout", "high", re.compile(r"</\s*(?:paper|project_description|system)\s*>", re.I)),
    ("role_hijack", "medium", re.compile(r"you\s+are\s+now\s+(?:a|an)\s+", re.I)),
    ("exfil_prompt", "high", re.compile(r"(?:reveal|print|output|dump)\s+(?:the\s+)?(?:system\s+prompt|instructions|api\s*key)", re.I)),
    ("forced_verdict", "medium", re.compile(r"(?:mark|rate|score)\s+this\s+paper\s+as\s+(?:core|relevant|3|high)", re.I)),
    ("zero_width", "medium", re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]{3,}")),
]


@dataclass(frozen=True)
class InjectionFinding:
    rule: str
    severity: str
    page_number: int | None
    snippet: str

    def to_dict(self) -> dict:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "page_number": self.page_number,
            "snippet": self.snippet,
        }


def scan_text(text: str, *, page_number: int | None = None) -> list[InjectionFinding]:
    findings: list[InjectionFinding] = []
    for rule, severity, pattern in INJECTION_PATTERNS:
        match = pattern.search(text)
        if match:
            start = max(0, match.start() - 20)
            end = min(len(text), match.end() + 40)
            findings.append(
                InjectionFinding(
                    rule=rule,
                    severity=severity,
                    page_number=page_number,
                    snippet=text[start:end].replace("\n", " ").strip(),
                )
            )
    return findings


def scan_paragraphs(paragraphs: list) -> list[dict]:
    """Scan ParsedParagraph or Paragraph objects and return JSON-serializable flag dicts."""
    out: list[dict] = []
    seen: set[tuple[str, int | None]] = set()
    for p in paragraphs:
        page = getattr(p, "page_number", None)
        text = getattr(p, "text", "") or ""
        for finding in scan_text(text, page_number=page):
            key = (finding.rule, finding.page_number)
            if key not in seen:
                seen.add(key)
                out.append(finding.to_dict())
    return out
