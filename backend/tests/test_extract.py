import pytest
from pydantic import ValidationError

from app import extract
from app.extract import (
    Extraction,
    ExtractedClaim,
    build_prioritized_paper_text,
    classify_paragraphs,
    run_extraction,
)
from app.pdf import ParsedParagraph
from app.screening_extract import ScreeningSuggestion
from tests.test_api import use_fake_deepseek


def test_classify_paragraphs_tracks_section_headings():
    paragraphs = [
        ParsedParagraph(1, "Cool Paper Title"),
        ParsedParagraph(1, "Abstract. We study rankings."),
        ParsedParagraph(2, "1 Introduction. Rankings are hard."),
        ParsedParagraph(3, "2 Related Work. Prior systems exist."),
        ParsedParagraph(4, "3 Method. We ran a lab study."),
        ParsedParagraph(5, "4 Results. Accuracy was 92%."),
        ParsedParagraph(6, "5 Discussion. Slope lines clutter."),
        ParsedParagraph(7, "References. [1] Someone."),
    ]
    labels = [section for section, _ in classify_paragraphs(paragraphs)]
    assert labels == [
        "other",
        "abstract",
        "introduction",
        "related",
        "method",
        "results",
        "discussion",
        "references",
    ]


def test_prioritized_text_keeps_method_drops_references():
    paragraphs = [
        ParsedParagraph(1, "Abstract. Gap in ranking tools."),
        ParsedParagraph(2, "2 Related Work. " + ("prior art. " * 400)),
        ParsedParagraph(3, "3 Method. We recruited 24 participants in a lab setting."),
        ParsedParagraph(4, "4 Results. Mean task time dropped 18% versus spreadsheets."),
        ParsedParagraph(5, "5 Discussion. Limited to one domain."),
        ParsedParagraph(6, "References. " + ("Citation et al. 2020. " * 200)),
    ]
    text = build_prioritized_paper_text(paragraphs, max_chars=8_000)
    assert "24 participants" in text
    assert "18% versus spreadsheets" in text
    assert "Limited to one domain" in text
    assert "Gap in ranking tools" in text
    assert "Citation et al" not in text


@pytest.mark.parametrize("score", [0, 1, 2, 3])
def test_screening_parser_accepts_v2_relevance_values(score):
    result = ScreeningSuggestion.model_validate(
        {
            "relevance": score,
            "relevance_reason": "This informs the study's task design.",
            "relevance_basis": "task",
        }
    )
    assert result.relevance == score


@pytest.mark.parametrize(
    "score,basis",
    [(4, "task"), (-1, "task"), (2, "invalid"), (2, None)],
)
def test_screening_parser_rejects_invalid_v2_relevance(score, basis):
    with pytest.raises(ValidationError):
        ScreeningSuggestion.model_validate(
            {
                "relevance": score,
                "relevance_reason": "This informs the study's task design.",
                "relevance_basis": basis,
            }
        )


def test_long_paper_uses_two_column_passes(monkeypatch):
    pass_a = Extraction(
        title="Long Paper",
        authors="A",
        year="2024",
        claims=[
            ExtractedClaim(
                column="Problem",
                kind="extract",
                text="Gap.",
                quote="gap text",
                rationale=None,
            ),
            ExtractedClaim(
                column="Method",
                kind="extract",
                text="Study.",
                quote="study text",
                rationale=None,
            ),
        ],
    )
    pass_b = Extraction(
        title="Long Paper",
        authors="A",
        year="2024",
        claims=[
            ExtractedClaim(
                column="Finding",
                kind="extract",
                text="Result.",
                quote="result text",
                rationale=None,
            ),
            ExtractedClaim(
                column="Limitations",
                kind="inference",
                text="No baseline.",
                quote=None,
                rationale="Eval has one condition.",
            ),
            ExtractedClaim(
                column="So what",
                kind="draft",
                text="They did not study X; my project does X.",
                quote=None,
                rationale=None,
            ),
        ],
    )
    completions = use_fake_deepseek(
        monkeypatch,
        [(pass_a.model_dump_json(), "stop"), (pass_b.model_dump_json(), "stop")],
    )
    long_paragraphs = [
        ParsedParagraph(1, "Abstract. " + ("word " * 200)),
        ParsedParagraph(2, "3 Method. " + ("method " * 2000)),
        ParsedParagraph(3, "4 Results. " + ("result " * 2000)),
        ParsedParagraph(4, "5 Discussion. " + ("limit " * 1000)),
    ]
    assert sum(len(p.text) for p in long_paragraphs) >= extract.LONG_PAPER_CHARS
    result = run_extraction(long_paragraphs, "I study timed spreadsheet baselines.")
    assert len(completions.requests) == 2
    assert "Problem and Method" in completions.requests[0]["messages"][0]["content"]
    assert "Finding and Limitations" in completions.requests[1]["messages"][0]["content"]
    assert [c.column for c in result.claims] == [
        "Problem",
        "Method",
        "Finding",
        "Limitations",
        "So what",
    ]
    assert "did not study X" in result.claims[-1].text


def test_system_prompt_defines_columns():
    from app.ai_prompts import default_extraction_prompt

    prompt = default_extraction_prompt().lower()
    assert "research question" in prompt
    assert "participants" in prompt
    assert "exact numbers" in prompt or "effect sizes" in prompt
    assert "author-stated" in prompt
    assert "did not do" in prompt


def test_length_truncation_falls_back_to_two_pass(monkeypatch):
    pass_a = Extraction(
        title="T",
        authors="",
        year="",
        claims=[
            ExtractedClaim(column="Problem", kind="extract", text="P", quote="q", rationale=None),
            ExtractedClaim(column="Method", kind="extract", text="M", quote="q", rationale=None),
        ],
    )
    pass_b = Extraction(
        title="T",
        authors="",
        year="",
        claims=[
            ExtractedClaim(column="Finding", kind="extract", text="F", quote="q", rationale=None),
            ExtractedClaim(
                column="So what",
                kind="draft",
                text="They skipped Y; my project does Y.",
                quote=None,
                rationale=None,
            ),
        ],
    )
    # First single-pass attempt truncated twice, then two-pass succeeds.
    use_fake_deepseek(
        monkeypatch,
        [
            ("{", "length"),
            ("{", "length"),
            (pass_a.model_dump_json(), "stop"),
            (pass_b.model_dump_json(), "stop"),
        ],
    )
    result = run_extraction([ParsedParagraph(1, "Abstract. Tiny.")], "")
    assert any(c.column == "So what" for c in result.claims)
