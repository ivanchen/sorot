"""Unified LLM and embedding client resolver (Feature 6)."""

from __future__ import annotations

import os
from dataclasses import dataclass

import httpx
import openai
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.llm_providers import PRESETS, cloudflare_base_url, validate_base_url
from app.models import UserProviderKey
from app.secret_box import decrypt_secret, provider_key_aad


@dataclass(frozen=True)
class ResolvedLlm:
    client: openai.OpenAI
    model: str
    provider: str
    key_source: str
    key_id: int | None

    def trace_fields(self) -> dict:
        return {
            "provider": self.provider,
            "key_source": self.key_source,
            "key_id": self.key_id,
        }


@dataclass(frozen=True)
class ResolvedEmbedding:
    client: openai.OpenAI
    model: str
    provider: str
    dimensions: int | None
    query_prefix: str
    document_prefix: str


def _http_client(timeout: float) -> httpx.Client:
    return httpx.Client(follow_redirects=False, timeout=timeout)


def resolve_llm(
    db: Session | None = None,
    user_id: int | None = None,
    *,
    timeout: float = 300.0,
) -> ResolvedLlm:
    allow_private = os.environ.get("BYOK_ALLOW_PRIVATE_URLS", "false").lower() == "true"
    byok_enabled = os.environ.get("BYOK_USER_KEYS_ENABLED", "false").lower() == "true"

    if byok_enabled and db is not None and user_id is not None:
        row = db.scalar(
            select(UserProviderKey).where(
                UserProviderKey.user_id == user_id,
                UserProviderKey.purpose == "llm",
                UserProviderKey.is_active.is_(True),
            )
        )
        if row is not None:
            preset = PRESETS[row.provider]
            raw_url = row.base_url or preset.default_base_url or ""
            base_url = validate_base_url(raw_url, allow_private=allow_private)
            api_key = decrypt_secret(
                row.ciphertext,
                row.nonce,
                row.key_version,
                aad=provider_key_aad(user_id, "llm", row.provider),
            )
            client = openai.OpenAI(
                api_key=api_key,
                base_url=base_url,
                timeout=timeout,
                http_client=_http_client(timeout),
            )
            return ResolvedLlm(
                client=client,
                model=row.model or preset.default_model or settings.deepseek_model,
                provider=row.provider,
                key_source="byo",
                key_id=row.id,
            )

    client = openai.OpenAI(
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        timeout=timeout,
    )
    return ResolvedLlm(
        client=client,
        model=settings.deepseek_model,
        provider="deepseek",
        key_source="server",
        key_id=None,
    )


def resolve_embedding(*, timeout: float = 60.0) -> ResolvedEmbedding | None:
    provider = os.environ.get("EMBEDDING_PROVIDER", "").strip()
    api_key = os.environ.get("EMBEDDING_API_KEY", "").strip()
    if not provider or not api_key:
        return None
    preset = PRESETS.get(provider)
    base_url = os.environ.get("EMBEDDING_BASE_URL", "").strip()
    if not base_url and provider == "cloudflare_workers_ai":
        acct = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
        if acct:
            base_url = cloudflare_base_url(acct)
    elif not base_url and preset and preset.default_base_url:
        base_url = preset.default_base_url
    model = os.environ.get("EMBEDDING_MODEL", "").strip() or (preset.default_model if preset else "")
    dims_raw = os.environ.get("EMBEDDING_DIMENSIONS", "").strip()
    dims = int(dims_raw) if dims_raw.isdigit() else None
    q_prefix = os.environ.get("EMBEDDING_QUERY_PREFIX", "")
    d_prefix = os.environ.get("EMBEDDING_DOCUMENT_PREFIX", "")
    if provider == "cloudflare_workers_ai" and model == "@cf/google/embeddinggemma-2":
        q_prefix = q_prefix or "task: search result | query: "
        d_prefix = d_prefix or "title: none | text: "
    client = openai.OpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=timeout,
        http_client=_http_client(timeout),
    )
    return ResolvedEmbedding(
        client=client,
        model=model,
        provider=provider,
        dimensions=dims,
        query_prefix=q_prefix,
        document_prefix=d_prefix,
    )
