"""Background evaluation runner and regression comparison."""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.eval_metrics import percentile
from app.extract import run_extraction
from app.golden_set import expected_label
from app.judge import JUDGE_PROMPT_VERSION, judge_claim, judge_prompt_hash
from app.llm_trace import TraceContext, trace_context
from app.models import EvalResult, EvalRun, GoldenItem, User, utc_now
from app.pdf import ParsedParagraph
from app.verify import locate_quote

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sorot-eval")


def mark_interrupted_runs(session_factory: Callable[[], Session] | None = None) -> int:
    factory = session_factory or SessionLocal
    with factory() as db:
        runs = list(db.scalars(select(EvalRun).where(EvalRun.status.in_(("queued", "running")))))
        for run in runs:
            run.status = "failed"
            run.error = "interrupted"
            run.finished_at = utc_now()
        db.commit()
        return len(runs)


def _normalize_judge_to_expected(label: str | None) -> str | None:
    if label == "partly_correct":
        return "incorrect"
    return label


def compute_run_metrics(
    results: Sequence[EvalResult], items: Sequence[GoldenItem]
) -> dict:
    total = len(items)
    errors = sum(1 for r in results if r.error is not None)
    judged_rows = [r for r in results if r.error is None and r.judge_label is not None]
    judged = len(judged_rows)
    latencies = [float(r.latency_ms) for r in results if r.latency_ms is not None]
    p95 = percentile(latencies, 95)

    labels = ("correct", "incorrect", "not_found")
    confusion: dict[str, dict[str, int]] = {
        exp: {pred: 0 for pred in labels} for exp in labels
    }

    agrees_count = 0
    for r in judged_rows:
        exp = r.expected_label if r.expected_label in labels else "not_found"
        pred = _normalize_judge_to_expected(r.judge_label)
        pred = pred if pred in labels else "not_found"
        confusion[exp][pred] += 1
        if r.agrees:
            agrees_count += 1

    agreement = round(agrees_count / judged, 4) if judged else 0.0

    # Cohen's kappa
    cohen_kappa = 0.0
    if judged > 0:
        pe = 0.0
        for lbl in labels:
            row_sum = sum(confusion[lbl].values())
            col_sum = sum(confusion[e][lbl] for e in labels)
            pe += (row_sum / judged) * (col_sum / judged)
        if pe < 1.0:
            cohen_kappa = round((agreement - pe) / (1.0 - pe), 4)

    per_label: dict[str, dict[str, float]] = {}
    for lbl in labels:
        tp = confusion[lbl][lbl]
        fp = sum(confusion[e][lbl] for e in labels if e != lbl)
        fn = sum(confusion[lbl][p] for p in labels if p != lbl)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        per_label[lbl] = {
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
        }

    return {
        "items": total,
        "judged": judged,
        "errors": errors,
        "agreement": agreement,
        "cohen_kappa": cohen_kappa,
        "per_label": per_label,
        "confusion": confusion,
        "cost_usd": None,
        "p95_latency_ms": int(round(p95)) if p95 is not None else None,
    }


def compare_runs(
    run: EvalRun, baseline: EvalRun, threshold: float | None = None
) -> tuple[str, dict]:
    thresh = settings.eval_regression_threshold if threshold is None else threshold
    delta: dict[str, float] = {}
    primary_key = "agreement" if run.kind == "judge" else "quote_accuracy"

    for key in ("agreement", "quote_accuracy"):
        cur = run.metrics.get(key) if isinstance(run.metrics, dict) else None
        base = baseline.metrics.get(key) if isinstance(baseline.metrics, dict) else None
        if isinstance(cur, (int, float)) and isinstance(base, (int, float)):
            delta[key] = round(float(cur) - float(base), 4)

    primary_delta = delta.get(primary_key, 0.0)
    if primary_delta < -thresh:
        verdict = "regressed"
    elif primary_delta > thresh:
        verdict = "improved"
    else:
        verdict = "ok"
    return verdict, {"delta": delta}


def _load_golden_items(db: Session, user_id: int, dataset: str, split: str) -> list[GoldenItem]:
    stmt = select(GoldenItem).where(
        GoldenItem.user_id == user_id, GoldenItem.dataset == dataset
    )
    if split != "all":
        stmt = stmt.where(GoldenItem.split == split)
    return list(db.scalars(stmt.order_by(GoldenItem.id)))


def run_judge_eval(
    run_id: int, session_factory: Callable[[], Session] | None = None
) -> None:
    factory = session_factory or SessionLocal
    with factory() as db:
        run = db.get(EvalRun, run_id)
        if run is None:
            return
        run.status = "running"
        db.commit()
        user_id = run.user_id
        dataset = run.dataset
        split = run.split
        baseline_id = run.baseline_run_id

    try:
        with factory() as db:
            items = _load_golden_items(db, user_id, dataset, split)
            results: list[EvalResult] = []
            with trace_context(TraceContext(purpose="judge", user_id=user_id)):
                for item in items:
                    exp = expected_label(item.human_verdict)
                    start = time.monotonic()
                    verdict = judge_claim(item.claim_text, item.claim_quote, item.paragraphs)
                    latency_ms = int((time.monotonic() - start) * 1000)
                    if verdict is None:
                        res = EvalResult(
                            run_id=run_id,
                            golden_item_id=item.id,
                            expected_label=exp,
                            agrees=None,
                            latency_ms=latency_ms,
                            error="judge_failed",
                        )
                    else:
                        agrees = _normalize_judge_to_expected(verdict.label) == exp
                        res = EvalResult(
                            run_id=run_id,
                            golden_item_id=item.id,
                            judge_label=verdict.label,
                            judge_reason=verdict.reason,
                            judge_confidence=verdict.confidence,
                            expected_label=exp,
                            agrees=agrees,
                            latency_ms=latency_ms,
                        )
                    db.add(res)
                    results.append(res)
            db.commit()

            run = db.get(EvalRun, run_id)
            if run is None:
                return
            run.metrics = compute_run_metrics(results, items)
            if baseline_id is not None:
                baseline = db.get(EvalRun, baseline_id)
                if baseline is not None and baseline.user_id == user_id:
                    verdict_str, _ = compare_runs(run, baseline)
                    run.regression = verdict_str
            run.status = "done"
            run.finished_at = utc_now()
            db.commit()
    except Exception as exc:  # noqa: BLE001
        logger.exception("Eval run %s failed", run_id)
        with factory() as db:
            run = db.get(EvalRun, run_id)
            if run is not None:
                run.status = "failed"
                run.error = str(exc)[:500]
                run.finished_at = utc_now()
                db.commit()


def run_extraction_eval(
    run_id: int, session_factory: Callable[[], Session] | None = None
) -> None:
    factory = session_factory or SessionLocal
    with factory() as db:
        run = db.get(EvalRun, run_id)
        if run is None:
            return
        run.status = "running"
        db.commit()
        user_id = run.user_id
        dataset = run.dataset
        split = run.split
        baseline_id = run.baseline_run_id

    try:
        with factory() as db:
            items = _load_golden_items(db, user_id, dataset, split)
            verified_total = 0
            extract_total = 0
            latencies: list[float] = []
            with trace_context(TraceContext(purpose="extraction", user_id=user_id)):
                for item in items:
                    paragraphs = [
                        ParsedParagraph(
                            page_number=int(p.get("page_number", 1)),
                            text=str(p.get("text", "")),
                        )
                        for p in item.paragraphs
                    ]
                    para_texts = [p.text for p in paragraphs]
                    start = time.monotonic()
                    try:
                        extraction = run_extraction(paragraphs, "")
                        latency_ms = int((time.monotonic() - start) * 1000)
                        latencies.append(float(latency_ms))
                        statuses = []
                        for c in extraction.claims:
                            if c.kind == "extract":
                                extract_total += 1
                                status, _ = locate_quote(c.quote or "", para_texts)
                                statuses.append(status)
                                if status in ("verified", "verified_loose"):
                                    verified_total += 1
                        quote_status = "verified" if any(s in ("verified", "verified_loose") for s in statuses) else "not_found"
                        db.add(
                            EvalResult(
                                run_id=run_id,
                                golden_item_id=item.id,
                                expected_label=expected_label(item.human_verdict),
                                quote_status=quote_status,
                                latency_ms=latency_ms,
                            )
                        )
                    except Exception as exc:  # noqa: BLE001
                        db.add(
                            EvalResult(
                                run_id=run_id,
                                golden_item_id=item.id,
                                expected_label=expected_label(item.human_verdict),
                                error=str(exc)[:500],
                            )
                        )
            db.commit()

            run = db.get(EvalRun, run_id)
            if run is None:
                return
            p95 = percentile(latencies, 95)
            run.metrics = {
                "items": len(items),
                "extract_claims": extract_total,
                "quote_accuracy": round(verified_total / extract_total, 4) if extract_total else 0.0,
                "p95_latency_ms": int(round(p95)) if p95 is not None else None,
            }
            if baseline_id is not None:
                baseline = db.get(EvalRun, baseline_id)
                if baseline is not None and baseline.user_id == user_id:
                    verdict_str, _ = compare_runs(run, baseline)
                    run.regression = verdict_str
            run.status = "done"
            run.finished_at = utc_now()
            db.commit()
    except Exception as exc:  # noqa: BLE001
        logger.exception("Extraction eval run %s failed", run_id)
        with factory() as db:
            run = db.get(EvalRun, run_id)
            if run is not None:
                run.status = "failed"
                run.error = str(exc)[:500]
                run.finished_at = utc_now()
                db.commit()


def start_eval_run(
    db: Session,
    user: User,
    *,
    dataset: str,
    split: str,
    kind: str,
    baseline_run_id: int | None,
    session_factory: Callable[[], Session] | None = None,
) -> EvalRun:
    run = EvalRun(
        user_id=user.id,
        dataset=dataset,
        split=split,
        kind=kind,
        model=settings.judge_model if kind == "judge" else settings.deepseek_model,
        judge_prompt_hash=judge_prompt_hash() if kind == "judge" else None,
        prompt_version=JUDGE_PROMPT_VERSION if kind == "judge" else "default",
        status="queued",
        baseline_run_id=baseline_run_id,
        metrics={},
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    worker = run_judge_eval if kind == "judge" else run_extraction_eval
    _executor.submit(worker, run.id, session_factory)
    return run
