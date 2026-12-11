"""Pure metric computations for evaluation and tracing."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Claim, LlmTrace, Paper


@dataclass
class ClaimStats:
    extract_claims: int = 0
    verified: int = 0
    verified_loose: int = 0
    not_found: int = 0
    human_audited: int = 0
    human_correct: int = 0
    bulk_accepted: int = 0
    edited_by_human: int = 0
    support: dict[str, int] = field(
        default_factory=lambda: {
            "supported": 0,
            "partial": 0,
            "unsupported": 0,
            "unchecked": 0,
        }
    )


def _eligible_claims(claims: Sequence[Claim]) -> list[Claim]:
    return [c for c in claims if getattr(c, "origin", "initial") != "grokbot_suggestion"]


def claim_stats(claims: Sequence[Claim]) -> ClaimStats:
    stats = ClaimStats()
    for claim in _eligible_claims(claims):
        if claim.kind == "extract":
            stats.extract_claims += 1
            if claim.verification_status == "verified":
                stats.verified += 1
            elif claim.verification_status == "verified_loose":
                stats.verified_loose += 1
            elif claim.verification_status == "not_found":
                stats.not_found += 1

        if claim.verdict_source == "human" and claim.verdict in ("correct", "wrong", "unsure"):
            stats.human_audited += 1
            if claim.verdict == "correct":
                stats.human_correct += 1
        elif claim.verdict_source == "bulk":
            stats.bulk_accepted += 1

        if claim.original_ai_text is not None and claim.text != claim.original_ai_text:
            stats.edited_by_human += 1

        sup = claim.quote_support or "unchecked"
        if sup in stats.support:
            stats.support[sup] += 1
        else:
            stats.support["unchecked"] += 1
    return stats


def quote_accuracy(stats: ClaimStats) -> float | None:
    if stats.extract_claims == 0:
        return None
    return round((stats.verified + stats.verified_loose) / stats.extract_claims, 4)


def fabricated_quote_rate(stats: ClaimStats) -> float | None:
    if stats.extract_claims == 0:
        return None
    return round(stats.not_found / stats.extract_claims, 4)


def audit_pass_rate(stats: ClaimStats) -> float | None:
    if stats.human_audited == 0:
        return None
    return round(stats.human_correct / stats.human_audited, 4)


def hallucination_rate(claims: Sequence[Claim]) -> float | None:
    eligible = _eligible_claims(claims)
    if not eligible:
        return None
    bad = 0
    for c in eligible:
        is_bad = (
            (c.kind == "extract" and c.verification_status == "not_found")
            or c.quote_support == "unsupported"
            or (c.verdict_source == "human" and c.verdict == "wrong")
        )
        if is_bad:
            bad += 1
    return round(bad / len(eligible), 4)


def percentile(values: Sequence[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (p / 100.0) * (len(ordered) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(ordered) - 1)
    frac = rank - lo
    return float(ordered[lo] + frac * (ordered[hi] - ordered[lo]))


def trace_stats(traces: Sequence[LlmTrace]) -> dict:
    calls = len(traces)
    errors = sum(1 for t in traces if t.status != "ok")
    cost_values = [float(t.cost_usd) for t in traces if t.cost_usd is not None]
    cost_usd = round(sum(cost_values), 6) if cost_values else None
    input_tokens = sum(t.input_tokens or 0 for t in traces)
    output_tokens = sum(t.output_tokens or 0 for t in traces)
    latencies = [float(t.latency_ms) for t in traces]
    p50 = percentile(latencies, 50)
    p95 = percentile(latencies, 95)
    return {
        "calls": calls,
        "errors": errors,
        "cost_usd": cost_usd,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "p50_latency_ms": int(round(p50)) if p50 is not None else None,
        "p95_latency_ms": int(round(p95)) if p95 is not None else None,
    }


def metrics_by_model(
    db: Session,
    user_id: int,
    project_id: int | None,
    since: datetime | None,
) -> list[dict]:
    paper_stmt = select(Paper).where(Paper.user_id == user_id)
    if project_id is not None:
        paper_stmt = paper_stmt.where(Paper.project_id == project_id)
    if since is not None:
        paper_stmt = paper_stmt.where(Paper.created_at >= since)
    papers = list(db.scalars(paper_stmt))
    paper_ids = [p.id for p in papers]

    claims_by_paper: dict[int, list[Claim]] = defaultdict(list)
    if paper_ids:
        for c in db.scalars(select(Claim).where(Claim.paper_id.in_(paper_ids))):
            claims_by_paper[c.paper_id].append(c)

    trace_stmt = select(LlmTrace).where(LlmTrace.user_id == user_id)
    if project_id is not None:
        trace_stmt = trace_stmt.where(LlmTrace.project_id == project_id)
    if since is not None:
        trace_stmt = trace_stmt.where(LlmTrace.created_at >= since)
    traces = list(db.scalars(trace_stmt.order_by(LlmTrace.created_at.desc())))

    paper_model: dict[int, tuple[str, str]] = {}
    for t in traces:
        if t.purpose == "extraction" and t.paper_id is not None and t.paper_id not in paper_model:
            paper_model[t.paper_id] = (t.model, t.prompt_version or "default")

    grouped_papers: dict[tuple[str, str], set[int]] = defaultdict(set)
    grouped_claims: dict[tuple[str, str], list[Claim]] = defaultdict(list)
    grouped_cost: dict[tuple[str, str], list[float]] = defaultdict(list)

    for p in papers:
        key = paper_model.get(p.id, ("unknown", "unknown"))
        grouped_papers[key].add(p.id)
        grouped_claims[key].extend(claims_by_paper.get(p.id, []))

    for t in traces:
        key = (t.model, t.prompt_version or "default")
        if t.cost_usd is not None:
            grouped_cost[key].append(float(t.cost_usd))

    all_keys = sorted(set(grouped_papers.keys()) | set(grouped_cost.keys()))
    rows: list[dict] = []
    for model, prompt_version in all_keys:
        claims = grouped_claims.get((model, prompt_version), [])
        stats = claim_stats(claims)
        costs = grouped_cost.get((model, prompt_version), [])
        rows.append(
            {
                "model": model,
                "prompt_version": prompt_version,
                "papers": len(grouped_papers.get((model, prompt_version), set())),
                "extract_claims": stats.extract_claims,
                "quote_accuracy": quote_accuracy(stats),
                "hallucination_rate": hallucination_rate(claims),
                "audit_pass_rate": audit_pass_rate(stats),
                "cost_usd": round(sum(costs), 6) if costs else None,
            }
        )
    return rows
