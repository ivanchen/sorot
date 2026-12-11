"""Lightweight DeepSeek check: does the quote actually support the claim text?

This is separate from locate_quote() in verify.py, which only asks whether the
quote string appears in the paper. A real quote can still sit next to a wrong note.

Failures (missing API key, network, bad JSON) degrade to status "unchecked" so
the audit flow still works.
"""

from __future__ import annotations

import json
import logging
from typing import Literal

import openai
from pydantic import BaseModel, ValidationError

from app.config import settings
from app.llm_trace import traced_chat_completion

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT_SECONDS = 90
MAX_ATTEMPTS = 2
BATCH_SIZE = 20

SUPPORT_STATUSES = ("supported", "partial", "unsupported", "unchecked")
SupportStatus = Literal["supported", "partial", "unsupported", "unchecked"]

OUTPUT_EXAMPLE = {
    "results": [
        {"index": 0, "support": "supported"},
        {"index": 1, "support": "partial"},
        {"index": 2, "support": "unsupported"},
    ]
}

SYSTEM_PROMPT = f"""You check whether a quoted span from a paper supports a short note \
(claim) written about that paper.

For each item, label support as:
- "supported": the quote states or clearly entails the claim (including numbers).
- "partial": the quote is related but misses a key detail, number, comparison, or hedge in the claim.
- "unsupported": the quote does not support the claim (wrong topic, contradicts, or is irrelevant).

Judge only claim vs quote. Do not use outside knowledge. Answer with one JSON object:
{json.dumps(OUTPUT_EXAMPLE, indent=2)}
Every input index must appear exactly once. `support` must be supported, partial, or unsupported."""


class SupportItem(BaseModel):
    index: int
    support: Literal["supported", "partial", "unsupported"]


class SupportResponse(BaseModel):
    results: list[SupportItem]


def _client() -> openai.OpenAI | None:
    if not settings.deepseek_api_key:
        return None
    return openai.OpenAI(
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )


def _request_json(
    client: openai.OpenAI, messages: list[dict], *, attempt: int = 1
) -> str | None:
    try:
        response = traced_chat_completion(
            client,
            model=settings.deepseek_model,
            messages=messages,
            attempt=attempt,
            purpose="quote_support",
            response_format={"type": "json_object"},
            max_tokens=2048,
            temperature=0,
        )
    except Exception as error:  # noqa: BLE001 — degrade gracefully
        logger.warning("Quote-support check API call failed: %s", error)
        return None
    return response.choices[0].message.content or ""


def _check_batch(client: openai.OpenAI, pairs: list[tuple[str, str]]) -> dict[int, SupportStatus]:
    """pairs are (claim_text, quote) with local indices 0..n-1."""
    payload = [
        {"index": index, "claim": text, "quote": quote} for index, (text, quote) in enumerate(pairs)
    ]
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": "Label support for each item:\n" + json.dumps(payload, indent=2),
        },
    ]
    for attempt in range(MAX_ATTEMPTS):
        content = _request_json(client, messages, attempt=attempt + 1)
        if content is None:
            return {}
        try:
            parsed = SupportResponse.model_validate_json(content)
        except ValidationError as error:
            if attempt + 1 >= MAX_ATTEMPTS:
                logger.warning("Quote-support check JSON invalid: %s", error.errors()[:2])
                return {}
            messages += [
                {"role": "assistant", "content": content},
                {
                    "role": "user",
                    "content": "JSON invalid. Answer again with one object matching the required shape.",
                },
            ]
            continue
        out: dict[int, SupportStatus] = {}
        for item in parsed.results:
            if 0 <= item.index < len(pairs):
                out[item.index] = item.support
        return out
    return {}


def check_quote_support(pairs: list[tuple[str, str | None]]) -> list[SupportStatus]:
    """Return a support status per (claim_text, quote) pair.

    Non-extract rows (missing quote) and API failures become "unchecked".
    """
    results: list[SupportStatus] = ["unchecked"] * len(pairs)
    checkable: list[tuple[int, str, str]] = []
    for index, (text, quote) in enumerate(pairs):
        if quote and quote.strip() and text.strip():
            checkable.append((index, text, quote))

    if not checkable:
        return results

    client = _client()
    if client is None:
        return results

    for start in range(0, len(checkable), BATCH_SIZE):
        chunk = checkable[start : start + BATCH_SIZE]
        batch_pairs = [(text, quote) for _index, text, quote in chunk]
        labeled = _check_batch(client, batch_pairs)
        for local_index, (global_index, _text, _quote) in enumerate(chunk):
            results[global_index] = labeled.get(local_index, "unchecked")
    return results
