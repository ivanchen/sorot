"""LLM-as-a-judge for evaluating claims against source paper paragraphs."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Literal

import openai
from pydantic import BaseModel, Field, ValidationError

from app.config import settings
from app.llm_trace import TraceContext, current_trace_context, trace_context, traced_chat_completion

logger = logging.getLogger(__name__)

JUDGE_PROMPT_VERSION = "judge_v1"
MAX_ATTEMPTS = 2
REQUEST_TIMEOUT_SECONDS = 90

JUDGE_SYSTEM_PROMPT = """You are a strict academic claim auditor.
Judge only the claim and its quote against the provided paper paragraphs.
Rules:
- If a quote is provided and does not appear in the paper paragraphs, label "not_found".
- Numbers, comparisons, and hedges in the claim must match the paper.
- Labels:
  - "correct": supported by the paper text and quote.
  - "partly_correct": related to the paper but misses a key detail, number, or hedge.
  - "incorrect": contradicts the paper or misstates its findings.
  - "not_found": quote or claim cannot be verified in the paper text.
Answer with one JSON object:
{"label": "correct|partly_correct|incorrect|not_found", "confidence": "high|medium|low", "reason": "short explanation"}"""


def judge_prompt_hash() -> str:
    return hashlib.sha256(JUDGE_SYSTEM_PROMPT.encode("utf-8")).hexdigest()


class JudgeVerdict(BaseModel):
    label: Literal["correct", "partly_correct", "incorrect", "not_found"]
    confidence: Literal["high", "medium", "low"]
    reason: str = Field(max_length=1000)


def _client() -> openai.OpenAI | None:
    if not settings.deepseek_api_key:
        return None
    return openai.OpenAI(
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )


def judge_claim(
    claim_text: str, claim_quote: str | None, paragraphs: list[dict]
) -> JudgeVerdict | None:
    client = _client()
    if client is None:
        return None

    paper_body = "\n\n".join(
        f"[p.{p.get('page_number', '?')}] {p.get('text', '')}" for p in paragraphs
    )[:40_000]
    user_payload = json.dumps(
        {"claim": claim_text, "quote": claim_quote, "paper": paper_body},
        ensure_ascii=False,
    )
    messages = [
        {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
        {"role": "user", "content": user_payload},
    ]

    existing = current_trace_context()
    ctx = TraceContext(
        purpose="judge",
        user_id=existing.user_id if existing else None,
        project_id=existing.project_id if existing else None,
        paper_id=existing.paper_id if existing else None,
        prompt_id=None,
        prompt_version=JUDGE_PROMPT_VERSION,
    )

    with trace_context(ctx):
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = traced_chat_completion(
                    client,
                    model=settings.judge_model,
                    messages=messages,
                    attempt=attempt,
                    purpose="judge",
                    response_format={"type": "json_object"},
                    max_tokens=512,
                    temperature=0,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Judge API call failed: %s", exc)
                return None

            content = response.choices[0].message.content or ""
            try:
                return JudgeVerdict.model_validate_json(content)
            except ValidationError as exc:
                if attempt >= MAX_ATTEMPTS:
                    logger.warning("Judge JSON invalid after %d attempts: %s", attempt, exc.errors()[:2])
                    return None
                messages = messages + [
                    {"role": "assistant", "content": content},
                    {
                        "role": "user",
                        "content": "Invalid JSON. Respond with one JSON object: {label, confidence, reason}.",
                    },
                ]
    return None
