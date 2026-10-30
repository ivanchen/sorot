"""Text normalization shared by PDF ingestion and quote verification.

Paragraphs are cleaned once at ingestion and stored that way, so the text the
model reads, the text we search, and the text the UI highlights are identical.
"""

import re

CHARACTER_REPLACEMENTS = {
    "ﬀ": "ff",
    "ﬁ": "fi",
    "ﬂ": "fl",
    "ﬃ": "ffi",
    "ﬄ": "ffl",
    "‘": "'",
    "’": "'",
    "‚": "'",
    "‛": "'",
    "′": "'",
    "“": '"',
    "”": '"',
    "„": '"',
    "″": '"',
    "‐": "-",
    "‑": "-",
    "‒": "-",
    "–": "-",
    "—": "-",
    "−": "-",
    " ": " ",
    " ": " ",
    " ": " ",
    "­": "",  # soft hyphen
    "​": "",  # zero-width space
}
TRANSLATION_TABLE = str.maketrans(CHARACTER_REPLACEMENTS)

# A hyphen at a line break is either a split word ("transduc-\ntion") or a real
# compound ("English-\nto-German"); we can't tell which, so keep the hyphen and drop
# only the line break. Quotes that spell the word whole still match loosely.
LINE_BREAK_HYPHEN = re.compile(r"(\w)-\s*\n\s*(\w)")
WHITESPACE = re.compile(r"\s+")


def clean_text(text: str) -> str:
    text = text.translate(TRANSLATION_TABLE)
    text = LINE_BREAK_HYPHEN.sub(r"\1-\2", text)
    return WHITESPACE.sub(" ", text).strip()
