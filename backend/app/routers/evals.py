"""Evaluation and tracing API endpoints (Feature 1)."""

from __future__ import annotations

from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import current_user
from app.config import settings
from app.db import get_db
from app.eval_metrics import (
    audit_pass_rate,
    claim_stats,
    fabricated_quote_rate,
    hallucination_rate,
    metrics_by_model,
    quote_accuracy,
    trace_stats,
)
from app.eval_runner import compare_runs, start_eval_run
from app.golden_set import snapshot_golden_items
from app.models import Claim, EvalResult, EvalRun, GoldenItem, LlmTrace, Paper, Project, User, utc_now

router = APIRouter(prefix="/api/evals", tags=["evals"])


def _iso(dt) -> str | None:
    if dt is None:
        return None
    return dt.isoformat() + "Z"


def _trace_summary(t: LlmTrace) -> dict:
    return {
        "id": t.id,
        "trace_id": t.trace_id,
        "purpose": t.purpose,
        "provider": t.provider,
        "model": t.model,
        "prompt_id": t.prompt_id,
        "prompt_version": t.prompt_version,
        "status": t.status,
        "latency_ms": t.latency_ms,
        "input_tokens": t.input_tokens,
        "output_tokens": t.output_tokens,
        "cost_usd": float(t.cost_usd) if t.cost_usd is not None else None,
        "paper_id": t.paper_id,
        "project_id": t.project_id,
        "created_at": _iso(t.created_at),
    }


def _run_summary(r: EvalRun) -> dict:
    return {
        "id": r.id,
        "dataset": r.dataset,
        "split": r.split,
        "kind": r.kind,
        "model": r.model,
        "prompt_version": r.prompt_version,
        "status": r.status,
        "metrics": r.metrics or {},
        "regression": r.regression,
        "error": r.error,
        "baseline_run_id": r.baseline_run_id,
        "started_at": _iso(r.started_at),
        "finished_at": _iso(r.finished_at),
    }


@router.get("/overview")
def evals_overview(
    project_id: int | None = Query(default=None),
    days: int | None = Query(default=30, ge=1, le=3650),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    if project_id is not None:
        proj = db.get(Project, project_id)
        if proj is None or proj.user_id != user.id:
            raise HTTPException(status_code=404, detail="Project not found.")

    since = utc_now() - timedelta(days=days) if days is not None else None

    paper_stmt = select(Paper.id).where(Paper.user_id == user.id)
    if project_id is not None:
        paper_stmt = paper_stmt.where(Paper.project_id == project_id)
    if since is not None:
        paper_stmt = paper_stmt.where(Paper.created_at >= since)
    paper_ids = list(db.scalars(paper_stmt))

    claims: list[Claim] = []
    if paper_ids:
        claims = list(db.scalars(select(Claim).where(Claim.paper_id.in_(paper_ids))))

    c_stats = claim_stats(claims)

    trace_stmt = select(LlmTrace).where(LlmTrace.user_id == user.id)
    if project_id is not None:
        trace_stmt = trace_stmt.where(LlmTrace.project_id == project_id)
    if since is not None:
        trace_stmt = trace_stmt.where(LlmTrace.created_at >= since)
    traces = list(db.scalars(trace_stmt))

    return {
        "window_days": days,
        "project_id": project_id,
        "claims": {
            "extract_claims": c_stats.extract_claims,
            "quote_accuracy": quote_accuracy(c_stats),
            "fabricated_quote_rate": fabricated_quote_rate(c_stats),
            "hallucination_rate": hallucination_rate(claims),
            "human_audited": c_stats.human_audited,
            "audit_pass_rate": audit_pass_rate(c_stats),
            "bulk_accepted": c_stats.bulk_accepted,
            "edited_by_human": c_stats.edited_by_human,
            "support": c_stats.support,
        },
        "traces": trace_stats(traces),
        "by_model": metrics_by_model(db, user.id, project_id, since),
    }


@router.get("/traces")
def list_traces(
    project_id: int | None = Query(default=None),
    paper_id: int | None = Query(default=None),
    purpose: str | None = Query(default=None),
    trace_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    filters = [LlmTrace.user_id == user.id]
    if project_id is not None:
        filters.append(LlmTrace.project_id == project_id)
    if paper_id is not None:
        filters.append(LlmTrace.paper_id == paper_id)
    if purpose:
        filters.append(LlmTrace.purpose == purpose)
    if trace_status:
        filters.append(LlmTrace.status == trace_status)

    total = int(db.scalar(select(func.count(LlmTrace.id)).where(*filters)) or 0)
    rows = list(
        db.scalars(
            select(LlmTrace)
            .where(*filters)
            .order_by(LlmTrace.created_at.desc(), LlmTrace.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return {"items": [_trace_summary(r) for r in rows], "total": total}


@router.get("/traces/{trace_id}")
def get_trace(
    trace_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    row = db.scalar(
        select(LlmTrace).where(LlmTrace.trace_id == trace_id, LlmTrace.user_id == user.id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Trace not found.")
    data = _trace_summary(row)
    data.update(
        {
            "attempt": row.attempt,
            "error_type": row.error_type,
            "request_chars": row.request_chars,
            "response_chars": row.response_chars,
            "request_text": row.request_text,
            "response_text": row.response_text,
        }
    )
    return data


class GoldenSnapshotRequest(BaseModel):
    dataset: str = Field(default="claims_v1", min_length=1, max_length=64)
    project_id: int | None = None
    dev_ratio: float = Field(default=0.3, ge=0.0, le=1.0)


@router.post("/golden/snapshot", status_code=status.HTTP_201_CREATED)
def create_golden_snapshot(
    body: GoldenSnapshotRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    if body.project_id is not None:
        proj = db.get(Project, body.project_id)
        if proj is None or proj.user_id != user.id:
            raise HTTPException(status_code=404, detail="Project not found.")
    return snapshot_golden_items(
        db,
        user,
        dataset=body.dataset,
        project_id=body.project_id,
        dev_ratio=body.dev_ratio,
    )


@router.get("/golden")
def list_golden_items(
    dataset: str = Query(default="claims_v1"),
    split: str | None = Query(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    filters = [GoldenItem.user_id == user.id, GoldenItem.dataset == dataset]
    if split:
        filters.append(GoldenItem.split == split)
    rows = list(db.scalars(select(GoldenItem).where(*filters).order_by(GoldenItem.id.desc())))
    return {
        "items": [
            {
                "id": item.id,
                "dataset": item.dataset,
                "paper_title": item.paper_title,
                "column_name": item.column_name,
                "kind": item.kind,
                "claim_text": item.claim_text,
                "claim_quote": item.claim_quote,
                "human_verdict": item.human_verdict,
                "split": item.split,
                "created_at": _iso(item.created_at),
            }
            for item in rows
        ],
        "total": len(rows),
    }


@router.delete("/golden/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_golden_item(
    item_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    item = db.get(GoldenItem, item_id)
    if item is None or item.user_id != user.id:
        raise HTTPException(status_code=404, detail="Golden item not found.")
    db.delete(item)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class StartRunRequest(BaseModel):
    dataset: str = Field(default="claims_v1", min_length=1, max_length=64)
    split: Literal["dev", "test", "all"] = "test"
    kind: Literal["judge", "extraction"] = "judge"
    baseline_run_id: int | None = None


@router.post("/runs", status_code=status.HTTP_202_ACCEPTED)
def create_eval_run(
    body: StartRunRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    if not settings.deepseek_api_key:
        raise HTTPException(status_code=503, detail="DEEPSEEK_API_KEY is not configured.")

    running = db.scalar(
        select(EvalRun).where(
            EvalRun.user_id == user.id, EvalRun.status.in_(("queued", "running"))
        )
    )
    if running is not None:
        raise HTTPException(status_code=409, detail="An eval run is already running.")

    filters = [GoldenItem.user_id == user.id, GoldenItem.dataset == body.dataset]
    if body.split != "all":
        filters.append(GoldenItem.split == body.split)
    count = int(db.scalar(select(func.count(GoldenItem.id)).where(*filters)) or 0)
    if count == 0:
        raise HTTPException(status_code=409, detail="No golden items found for dataset/split.")

    if body.baseline_run_id is not None:
        base = db.get(EvalRun, body.baseline_run_id)
        if base is None or base.user_id != user.id:
            raise HTTPException(status_code=404, detail="Baseline run not found.")

    run = start_eval_run(
        db,
        user,
        dataset=body.dataset,
        split=body.split,
        kind=body.kind,
        baseline_run_id=body.baseline_run_id,
    )
    return {"id": run.id, "status": run.status}


@router.get("/runs")
def list_eval_runs(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    rows = list(
        db.scalars(
            select(EvalRun).where(EvalRun.user_id == user.id).order_by(EvalRun.id.desc())
        )
    )
    return {"items": [_run_summary(r) for r in rows]}


@router.get("/runs/compare")
def compare_eval_runs(
    a: int = Query(...),
    b: int = Query(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    run_a = db.get(EvalRun, a)
    run_b = db.get(EvalRun, b)
    if run_a is None or run_a.user_id != user.id or run_b is None or run_b.user_id != user.id:
        raise HTTPException(status_code=404, detail="Eval run not found.")
    verdict, detail = compare_runs(run_b, run_a)
    return {
        "a": _run_summary(run_a),
        "b": _run_summary(run_b),
        "delta": detail["delta"],
        "verdict": verdict,
    }


@router.get("/runs/{run_id}")
def get_eval_run(
    run_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    run = db.get(EvalRun, run_id)
    if run is None or run.user_id != user.id:
        raise HTTPException(status_code=404, detail="Eval run not found.")
    results = list(
        db.scalars(
            select(EvalResult).where(EvalResult.run_id == run.id).order_by(EvalResult.id)
        )
    )
    data = _run_summary(run)
    data["results"] = [
        {
            "golden_item_id": r.golden_item_id,
            "judge_label": r.judge_label,
            "judge_reason": r.judge_reason,
            "judge_confidence": r.judge_confidence,
            "expected_label": r.expected_label,
            "agrees": r.agrees,
            "quote_status": r.quote_status,
            "latency_ms": r.latency_ms,
            "error": r.error,
        }
        for r in results
    ]
    return data
