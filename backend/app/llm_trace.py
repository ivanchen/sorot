"""LLM call tracing via stdlib contextvars (no OpenTelemetry dependency)."""

from __future__ import annotations

import contextvars
import hashlib
import json
import logging
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import openai
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.ai_prompts import system_prompt_for
from app.config import settings
from app.db import SessionLocal
from app.models import LlmTrace, utc_now

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TraceContext:
    purpose: str
    user_id: int | None = None
    project_id: int | None = None
    paper_id: int | None = None
    prompt_id: str | None = None
    prompt_version: str | None = None


_current: contextvars.ContextVar[TraceContext | None] = contextvars.ContextVar(
    "sorot_llm_trace_context", default=None
)


@contextmanager
def trace_context(ctx: TraceContext) -> Iterator[None]:
    token = _current.set(ctx)
    try:
        yield
    finally:
        _current.reset(token)


def current_trace_context() -> TraceContext | None:
    return _current.get()


def estimate_cost_usd(
    model: str, input_tokens: int | None, output_tokens: int | None
) -> float | None:
    if input_tokens is None and output_tokens is None:
        return None
    prices = settings.price_table.get(model)
    if not prices:
        return None
    in_rate = float(prices.get("input", 0.0))
    out_rate = float(prices.get("output", 0.0))
    in_cost = ((input_tokens or 0) / 1_000_000.0) * in_rate
    out_cost = ((output_tokens or 0) / 1_000_000.0) * out_rate
    return round(in_cost + out_cost, 6)


def prompt_fingerprint(
    system_prompt: str, prompt_id: str | None = None
) -> tuple[str, str]:
    digest = hashlib.sha256(system_prompt.encode("utf-8")).hexdigest()
    if prompt_id:
        try:
            default_text = system_prompt_for(None, prompt_id)
            if system_prompt == default_text:
                return digest, "default"
        except KeyError:
            pass
    return digest, f"custom:{digest[:8]}"


def _extract_system_prompt(messages: list[dict]) -> str | None:
    for msg in messages:
        if msg.get("role") == "system" and isinstance(msg.get("content"), str):
            return msg["content"]
    return None


def _write_trace_row(row: LlmTrace) -> None:
    try:
        with SessionLocal() as db:
            db.add(row)
            db.commit()
    except Exception as exc:  # noqa: BLE001 — tracing must never break LLM calls
        logger.warning("Failed to write LlmTrace row: %s", exc)


def traced_chat_completion(
    client: openai.OpenAI,
    *,
    model: str,
    messages: list[dict],
    attempt: int = 1,
    purpose: str | None = None,
    provider: str = "deepseek",
    **kwargs: Any,
) -> Any:
    """Call client.chat.completions.create and record an LlmTrace row."""
    if not settings.tracing_enabled:
        return client.chat.completions.create(model=model, messages=messages, **kwargs)

    ctx = _current.get()
    eff_purpose = purpose or (ctx.purpose if ctx else "unknown")
    prompt_id = ctx.prompt_id if ctx else None
    sys_prompt = _extract_system_prompt(messages)
    prompt_hash: str | None = None
    prompt_version: str | None = ctx.prompt_version if ctx else None
    if sys_prompt is not None:
        prompt_hash, computed_version = prompt_fingerprint(sys_prompt, prompt_id)
        if not prompt_version:
            prompt_version = computed_version

    request_serialized = json.dumps(messages, ensure_ascii=False)
    request_chars = len(request_serialized)
    start = time.monotonic()

    try:
        response = client.chat.completions.create(
            model=model, messages=messages, **kwargs
        )
    except Exception as exc:
        latency_ms = int((time.monotonic() - start) * 1000)
        _write_trace_row(
            LlmTrace(
                trace_id=uuid.uuid4().hex,
                user_id=ctx.user_id if ctx else None,
                project_id=ctx.project_id if ctx else None,
                paper_id=ctx.paper_id if ctx else None,
                purpose=eff_purpose,
                provider=provider,
                model=model,
                prompt_id=prompt_id,
                prompt_hash=prompt_hash,
                prompt_version=prompt_version,
                status="error",
                error_type=type(exc).__name__,
                attempt=attempt,
                input_tokens=None,
                output_tokens=None,
                cost_usd=None,
                latency_ms=latency_ms,
                request_chars=request_chars,
                response_chars=0,
                request_text=request_serialized if settings.trace_store_content else None,
                response_text=None,
                created_at=utc_now(),
            )
        )
        raise

    latency_ms = int((time.monotonic() - start) * 1000)
    choice = response.choices[0] if getattr(response, "choices", None) else None
    content = (getattr(getattr(choice, "message", None), "content", None) or "") if choice else ""
    finish_reason = getattr(choice, "finish_reason", None) if choice else None
    status = "truncated" if finish_reason == "length" else "ok"

    usage = getattr(response, "usage", None)
    input_tokens = getattr(usage, "prompt_tokens", None) if usage else None
    output_tokens = getattr(usage, "completion_tokens", None) if usage else None
    cost_usd = estimate_cost_usd(model, input_tokens, output_tokens)

    _write_trace_row(
        LlmTrace(
            trace_id=uuid.uuid4().hex,
            user_id=ctx.user_id if ctx else None,
            project_id=ctx.project_id if ctx else None,
            paper_id=ctx.paper_id if ctx else None,
            purpose=eff_purpose,
            provider=provider,
            model=model,
            prompt_id=prompt_id,
            prompt_hash=prompt_hash,
            prompt_version=prompt_version,
            status=status,
            error_type=None,
            attempt=attempt,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
            request_chars=request_chars,
            response_chars=len(content),
            request_text=request_serialized if settings.trace_store_content else None,
            response_text=content if settings.trace_store_content else None,
            created_at=utc_now(),
        )
    )
    return response


def purge_old_traces(db: Session, older_than_days: int) -> int:
    cutoff = utc_now() - timedelta(days=older_than_days)
    result = db.execute(delete(LlmTrace).where(LlmTrace.created_at < cutoff))
    db.commit()
    return int(result.rowcount or 0)
