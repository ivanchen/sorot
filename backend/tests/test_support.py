from dataclasses import replace
from types import SimpleNamespace

from paper_audit import support
from paper_audit.claims import apply_quote_support, claim_from_extracted
from paper_audit.extract import ExtractedClaim
from paper_audit.support import check_quote_support


def test_check_quote_support_unchecked_without_api_key(monkeypatch):
    monkeypatch.setattr(support, "settings", replace(support.settings, deepseek_api_key=None))
    assert check_quote_support([("Users were 40% faster.", "study with 8 participants")]) == [
        "unchecked"
    ]


def test_check_quote_support_empty_quote_is_unchecked(monkeypatch):
    monkeypatch.setattr(support, "settings", replace(support.settings, deepseek_api_key="k"))
    assert check_quote_support([("A claim.", None), ("B", "   ")]) == ["unchecked", "unchecked"]


def test_check_quote_support_labels_batch(monkeypatch):
    answers = [
        (
            '{"results": [{"index": 0, "support": "supported"}, {"index": 1, "support": "unsupported"}]}',
            "stop",
        )
    ]

    class FakeCompletions:
        def __init__(self):
            self.requests = []

        def create(self, **request):
            self.requests.append(request)
            content, finish_reason = answers.pop(0)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content=content),
                        finish_reason=finish_reason,
                    )
                ]
            )

    completions = FakeCompletions()
    monkeypatch.setattr(support, "settings", replace(support.settings, deepseek_api_key="test-key"))
    monkeypatch.setattr(support.openai, "OpenAI", lambda **kwargs: SimpleNamespace(chat=SimpleNamespace(completions=completions)))

    statuses = check_quote_support(
        [
            ("Evaluated with 8 participants.", "qualitative study with 8 participants"),
            ("Users were 40% faster.", "qualitative study with 8 participants"),
        ]
    )
    assert statuses == ["supported", "unsupported"]
    assert completions.requests[0]["response_format"] == {"type": "json_object"}


def test_check_quote_support_api_failure_degrades(monkeypatch):
    class Boom:
        def create(self, **request):
            raise RuntimeError("network down")

    monkeypatch.setattr(support, "settings", replace(support.settings, deepseek_api_key="test-key"))
    monkeypatch.setattr(
        support.openai,
        "OpenAI",
        lambda **kwargs: SimpleNamespace(chat=SimpleNamespace(completions=Boom())),
    )
    assert check_quote_support([("Claim.", "a real quote")]) == ["unchecked"]


def test_apply_quote_support_marks_not_found_unsupported(monkeypatch):
    import paper_audit.claims as claims_mod

    monkeypatch.setattr(
        claims_mod, "check_quote_support", lambda pairs: ["supported"] * len(pairs)
    )
    paragraphs = ["We ran a qualitative study with 8 participants."]
    good = claim_from_extracted(
        ExtractedClaim(
            column="Method",
            kind="extract",
            text="A study with 8 participants.",
            quote="qualitative study with 8 participants",
            rationale=None,
        ),
        position=0,
        paragraph_texts=paragraphs,
    )
    bad = claim_from_extracted(
        ExtractedClaim(
            column="Finding",
            kind="extract",
            text="40% faster.",
            quote="not in the paper at all",
            rationale=None,
        ),
        position=1,
        paragraph_texts=paragraphs,
    )
    draft = claim_from_extracted(
        ExtractedClaim(
            column="So what",
            kind="draft",
            text="They skipped X; my project does X.",
            quote=None,
            rationale=None,
        ),
        position=2,
        paragraph_texts=paragraphs,
    )
    apply_quote_support([good, bad, draft])
    assert good.quote_support == "supported"
    assert bad.quote_support == "unsupported"
    assert draft.quote_support == "unchecked"
