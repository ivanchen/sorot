"""Unit tests for app.eval_metrics."""

from types import SimpleNamespace

from app.eval_metrics import (
    audit_pass_rate,
    claim_stats,
    fabricated_quote_rate,
    hallucination_rate,
    percentile,
    quote_accuracy,
)


def _claim(**kw):
    defaults = dict(
        kind="extract",
        verification_status="verified",
        verdict=None,
        verdict_source=None,
        original_ai_text=None,
        text="note",
        quote_support="supported",
        origin="initial",
    )
    defaults.update(kw)
    return SimpleNamespace(**defaults)


def test_quote_accuracy_counts_verified_and_loose():
    stats = claim_stats(
        [
            _claim(verification_status="verified"),
            _claim(verification_status="verified_loose"),
            _claim(verification_status="not_found"),
            _claim(kind="inference", verification_status="none"),
        ]
    )
    assert quote_accuracy(stats) == round(2 / 3, 4)


def test_fabricated_quote_rate_only_extract_claims():
    stats = claim_stats(
        [
            _claim(kind="extract", verification_status="not_found"),
            _claim(kind="extract", verification_status="verified"),
            _claim(kind="draft", verification_status="not_found"),
        ]
    )
    assert fabricated_quote_rate(stats) == 0.5


def test_audit_pass_rate_ignores_bulk_accepted():
    stats = claim_stats(
        [
            _claim(verdict="correct", verdict_source="human"),
            _claim(verdict="wrong", verdict_source="human"),
            _claim(verdict="correct", verdict_source="bulk"),
        ]
    )
    assert stats.human_audited == 2
    assert stats.bulk_accepted == 1
    assert audit_pass_rate(stats) == 0.5


def test_hallucination_rate_union_of_not_found_unsupported_wrong():
    claims = [
        _claim(verification_status="not_found", quote_support="supported"),
        _claim(verification_status="verified", quote_support="unsupported"),
        _claim(verification_status="verified", quote_support="supported", verdict="wrong", verdict_source="human"),
        _claim(verification_status="verified", quote_support="supported", verdict="correct", verdict_source="human"),
    ]
    assert hallucination_rate(claims) == 0.75


def test_percentile_p50_p95_empty_returns_none():
    assert percentile([], 50) is None
    assert percentile([10.0, 20.0, 30.0, 40.0], 50) == 25.0
    assert percentile([10.0, 20.0, 30.0, 40.0], 95) is not None


def test_metrics_returns_none_when_no_claims():
    stats = claim_stats([])
    assert quote_accuracy(stats) is None
    assert fabricated_quote_rate(stats) is None
    assert audit_pass_rate(stats) is None
    assert hallucination_rate([]) is None
