"""Default and user-overridden system prompts for DeepSeek calls."""

from __future__ import annotations

import json
from typing import Any

from paper_audit.screening import SCREENING_CATEGORIES, TRUSTED_VENUES

PROMPT_IDS = ("extraction", "completeness_review", "screening", "column_refresh")

PROMPT_META: dict[str, dict[str, str]] = {
    "extraction": {
        "label": "PDF upload — column notes",
        "description": "When a PDF is uploaded, extracts Problem / Method / Finding / Limitations / So what claims.",
        "placeholders": "",
    },
    "completeness_review": {
        "label": "Audit — completeness check",
        "description": "After column summaries are filled, suggests missing claims.",
        "placeholders": "",
    },
    "screening": {
        "label": "Literature — venue screening",
        "description": "Infers venue, peer review, categories, and relevance on upload or Suggest with AI.",
        "placeholders": "",
    },
    "column_refresh": {
        "label": "Audit — Suggest again with AI",
        "description": "Re-generates notes for one column. Must include {column} where the column name is inserted.",
        "placeholders": "{column}",
    },
}

_EXTRACTION_OUTPUT = {
    "title": "Paper title",
    "authors": "First Author, Second Author",
    "year": "2024",
    "claims": [
        {
            "column": "Problem",
            "kind": "extract",
            "text": "Short note naming the research question or claimed gap.",
            "quote": "exact words copied from the paper",
            "rationale": None,
        },
        {
            "column": "Limitations",
            "kind": "extract",
            "text": "Author-stated limitation with concrete detail.",
            "quote": "exact words from the limitations or discussion section",
            "rationale": None,
        },
        {
            "column": "Limitations",
            "kind": "inference",
            "text": "Model-inferred gap the authors did not state.",
            "quote": None,
            "rationale": "Derived from the Evaluation section: only one condition was tested.",
        },
        {
            "column": "So what",
            "kind": "draft",
            "text": "This paper does X; my project does Y (which they did not). Gap: ______.",
            "quote": None,
            "rationale": "One sentence on why that link holds (overlap or gap vs the research question).",
        },
    ],
}

_COMPLETENESS_OUTPUT = {
    "overall_comment": "Problem and Method are solid; Finding could mention the user-study size.",
    "columns": [
        {"column": "Problem", "adequacy": "adequate", "comment": "Covers the main motivation."},
        {"column": "Finding", "adequacy": "partial", "comment": "Missing concrete outcome metrics."},
    ],
    "additional_claims": [
        {
            "column": "Finding",
            "kind": "extract",
            "text": "Participants completed tasks faster with the tool.",
            "quote": "exact words copied from the paper",
            "rationale": None,
        }
    ],
}

_SCREENING_OUTPUT = {
    "venue": "ieee_vis",
    "venue_other": "",
    "venue_trusted": "yes",
    "peer_reviewed": "yes",
    "categories": ["technique", "task"],
    "relevance": 2,
    "rationale": "Paper X overlaps the RQ on Y but does not study Z, so score 2 not 3.",
}

_COLUMN_REFRESH_CLAIM = {
    "column": "Problem",
    "kind": "extract",
    "text": "Short note.",
    "quote": "exact words from the paper",
    "rationale": None,
}


def _venue_options_block() -> str:
    lines = [f'- "{vid}": {label}' for vid, label in TRUSTED_VENUES]
    lines.append('- "other": use venue_other for the full name when none of the above match')
    return "\n".join(lines)


def _category_options_block() -> str:
    return ", ".join(f'"{cid}" ({label})' for cid, label in SCREENING_CATEGORIES)


def default_extraction_prompt() -> str:
    return f"""You help a graduate student write the related-work section of a research \
literature review. You read one paper and produce short notes the student will audit against \
the paper text.

Column definitions — put only this content in each column:
- Problem: the paper's research question; the gap it claims to fill; its stated contribution \
(what the authors say they add). Prefer the abstract and introduction. Do not put methods or results here.
- Method: study design (qualitative/quantitative/mixed, experiment, case study, etc.); \
participants or dataset and size; setting; baselines or conditions compared; measures/metrics. \
Prefer Method / Evaluation / Experimental Setup sections.
- Finding: main results with exact numbers or effect sizes and what they were compared against \
(baseline, condition, prior work). Prefer Results / Evaluation. Copy numbers exactly.
- Limitations: (1) author-stated limitations as kind "extract" with an exact quote from \
Limitations / Discussion / Threats to Validity; (2) separately, model-inferred gaps the paper \
does not admit as kind "inference" with rationale (no quote). Do not mix these into one claim.
- So what: exactly one kind "draft" claim. Name concretely at least one thing this paper did \
NOT do that the student's project does (or will do). Set `rationale` to one short sentence on \
why that link holds (overlap or gap vs the research question). If the project description is \
empty, write a fill-in-the-blank template that still names a concrete omitted dimension \
(e.g. population, task, metric, baseline) with blanks like ______, and set rationale to "".

Rules:
- Write claims in four columns: Problem, Method, Finding, Limitations. Aim for 1-3 claims per column.
- kind "extract": something the paper states. Give `quote`: an exact, contiguous span copied \
character for character from the paper text (10-40 words). No ellipses, no paraphrase, no \
stitching of separate sentences. Do not include the [p.N] markers. A program will search for \
the quote; if it is not found, the claim is treated as fabricated.
- kind "inference": your own reading that the paper does not state (for example a missing \
baseline). Set `quote` to null and explain in `rationale` which sections it is derived from. \
Use inference mainly in Limitations; do not invent Problem/Method/Finding facts.
- Copy numbers exactly. Do not round or convert them.
- Finally add exactly one claim in column "So what" with kind "draft", quote null.
- Fill title, authors (comma separated) and year from the paper; use "" if unknown.

Answer with one JSON object only, in exactly this shape:
{json.dumps(_EXTRACTION_OUTPUT, indent=2)}
`column` must be one of "Problem", "Method", "Finding", "Limitations", "So what". \
`kind` must be one of "extract", "inference", "draft"."""


def default_completeness_review_prompt() -> str:
    return f"""You review a graduate student's literature-review notes for ONE paper.

Column expectations:
- Problem: research question, claimed gap, stated contribution.
- Method: design, participants/dataset+size, setting, baselines/conditions, measures.
- Finding: main results with exact numbers/effect sizes and comparison targets.
- Limitations: author-stated (extract+quote) vs model-inferred (inference+rationale), kept separate.
- So what: names at least one concrete thing the paper did not do that the student's project does.

The student already audited initial AI notes and wrote one paragraph per column. Your job:
1. Judge whether each column summary is adequate for a related-work matrix (adequate / partial / weak).
2. Suggest NEW claims only where important paper content is missing from their summaries.
3. Do NOT repeat points already covered in existing notes or column summaries.
4. Prefer 0-2 additional claims total; only suggest more if a column is clearly weak.
5. For kind "extract": exact quote rules match initial extraction (10-40 words, contiguous, from paper).
6. For kind "inference": quote null, rationale required.
7. Do not add another "So what" draft claim; comment on So what in `columns` only.

Answer with one JSON object only:
{json.dumps(_COMPLETENESS_OUTPUT, indent=2)}
`adequacy` must be "adequate", "partial", or "weak". `additional_claims` may be []."""


def default_screening_prompt() -> str:
    return f"""You screen one academic paper for a visualization-focused literature review.

From the paper text (title page, header, footer, abstract, introduction), infer:
1. `venue`: pick the best matching id from this list, or "other":
{_venue_options_block()}
2. `venue_other`: required when venue is "other"; else "".
3. `venue_trusted`: "yes", "no", or "ask_staff" (use ask_staff for ACM CHI unless clearly visualization-only).
4. `peer_reviewed`: "yes" or "no" from publication type (journal/conference vs arXiv preprint, tech report).
5. `categories`: zero or more from: {_category_options_block()}
6. `relevance`: integer 1, 2, or 3 vs the student's research question.
   - 3 Relevant: the paper directly addresses that question.
   - 2 Related: useful background, but not the core question.
   - 1 Weak: little connection to the question.
7. `rationale`: 1-2 sentences tied to the student's research question (from project_description). \
State why the score is 3 (directly answers the RQ), 2 (background only), or 1 (thin link). \
Name overlap and gap; do not explain venue here.

If uncertain about venue, prefer "other" with venue_other set to the name you see. Do not guess DOI-only venues not in the text.

Answer with one JSON object only:
{json.dumps(_SCREENING_OUTPUT, indent=2)}
Do not set decision (Core/Backup/Discard); the student decides that."""


def default_column_refresh_prompt(column: str = "Problem") -> str:
    so_what = column == "So what"
    if so_what:
        claim_example = {
            "column": "So what",
            "kind": "draft",
            "text": "How this relates to my project.",
            "quote": None,
            "rationale": "One sentence on overlap or gap vs the research question.",
        }
    else:
        claim_example = {**_COLUMN_REFRESH_CLAIM, "column": column}
    example = {
        "reviews": [{"id": 42, "action": "keep"}, {"id": 43, "action": "drop"}],
        "claims": [claim_example],
    }
    return f"""You help a graduate student improve literature-review notes for ONE paper, \
for the "{column}" column only.

Rules:
- Each existing note has an `id`. Notes the student already judged (correct, wrong, unsure) are \
context only — do not include them in `reviews` and do not duplicate them in `claims`.
- For each unmarked note (verdict pending), check it against the paper. Put it in `reviews` with \
`action` "keep" when the note is still supported, or "drop" when it is wrong or unsupported.
- In `claims`, add 0-3 NEW notes for "{column}" only (exactly 0-1 draft if column is "So what") \
for important points still missing. Do not restate a note you kept. `claims` may be [].
- kind "extract": exact quote (10-40 words, contiguous, from paper), no [p.N] markers.
- kind "inference": quote null, rationale required.
{"- For So what: kind must be draft, quote null, one or two sentences linking to the project; rationale required (why that link vs the RQ). Only suggest a new draft if you dropped the pending one or none exists." if so_what else '- Do not use kind "draft" except for So what.'}

Answer with one JSON object only:
{json.dumps(example, indent=2)}
Each claim's `column` must be "{column}". `action` must be "keep" or "drop"."""


DEFAULT_BUILDERS = {
    "extraction": lambda **_: default_extraction_prompt(),
    "completeness_review": lambda **_: default_completeness_review_prompt(),
    "screening": lambda **_: default_screening_prompt(),
    "column_refresh": lambda column="Problem", **_: default_column_refresh_prompt(column),
}


def normalize_overrides(raw: dict | None) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for key in PROMPT_IDS:
        val = raw.get(key)
        if isinstance(val, str) and val.strip():
            out[key] = val.strip()
    return out


def apply_prompt_placeholders(text: str, **fmt: Any) -> str:
    """Replace known placeholders without interpreting other `{` (e.g. JSON examples)."""
    out = text
    if "column" in fmt:
        out = out.replace("{column}", str(fmt["column"]))
    return out


def system_prompt_for(overrides: dict | None, key: str, **fmt: Any) -> str:
    custom = normalize_overrides(overrides).get(key)
    if custom:
        return apply_prompt_placeholders(custom, **fmt)
    builder = DEFAULT_BUILDERS[key]
    text = builder(**fmt)
    return text if isinstance(text, str) else str(text)


def coerce_message_content(content: object, *, label: str = "prompt") -> str:
    if isinstance(content, str):
        return content
    if content is None:
        raise ValueError(f"{label} is missing")
    raise ValueError(f"{label} must be text, got {type(content).__name__}")


def prompts_catalog(overrides: dict | None) -> list[dict]:
    ov = normalize_overrides(overrides)
    items = []
    for key in PROMPT_IDS:
        meta = PROMPT_META[key]
        if key == "column_refresh":
            default = default_column_refresh_prompt("Problem")
            effective = system_prompt_for(overrides, key, column="Problem")
        else:
            default = DEFAULT_BUILDERS[key]()
            effective = system_prompt_for(overrides, key)
        items.append(
            {
                "id": key,
                "label": meta["label"],
                "description": meta["description"],
                "placeholders": meta["placeholders"],
                "default": default,
                "value": effective,
                "customized": key in ov,
            }
        )
    return items
