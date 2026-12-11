"""Provider presets and SSRF-safe base URL validation (Feature 6)."""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urlparse


@dataclass(frozen=True)
class ProviderPreset:
    name: str
    purposes: tuple[str, ...]
    default_base_url: str | None
    default_model: str | None
    base_url_required: bool
    model_required: bool


PRESETS: dict[str, ProviderPreset] = {
    "deepseek": ProviderPreset("deepseek", ("llm",), "https://api.deepseek.com", "deepseek-chat", False, False),
    "openai": ProviderPreset("openai", ("llm", "embedding"), "https://api.openai.com/v1", None, False, True),
    "azure_openai": ProviderPreset("azure_openai", ("llm", "embedding"), None, None, True, True),
    "gemini": ProviderPreset("gemini", ("llm", "embedding"), "https://generativelanguage.googleapis.com/v1beta/openai/", None, False, True),
    "openai_compatible": ProviderPreset("openai_compatible", ("llm", "embedding"), None, None, True, True),
    "cloudflare_workers_ai": ProviderPreset("cloudflare_workers_ai", ("embedding",), None, "@cf/google/embeddinggemma-2", False, False),
}


def cloudflare_base_url(account_id: str) -> str:
    return f"https://api.cloudflare.com/client/v4/accounts/{account_id.strip()}/ai/v1"


def _is_forbidden_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_unspecified
        or ip.is_reserved
    )


def validate_base_url(url: str, *, allow_private: bool = False) -> str:
    parsed = urlparse(url.strip())
    if parsed.username or parsed.password:
        raise ValueError("Credentials in base URL are not allowed.")
    host = parsed.hostname
    if not host:
        raise ValueError("Base URL must include a hostname.")
    if parsed.scheme == "http":
        if not (allow_private and host in {"localhost", "127.0.0.1"}):
            raise ValueError("Only https base URLs are allowed.")
    elif parsed.scheme != "https":
        raise ValueError("Unsupported URL scheme.")

    if parsed.port is not None and parsed.port != 443 and not allow_private:
        raise ValueError("Non-standard ports are not allowed.")

    if not allow_private:
        try:
            ipaddress.ip_address(host)
            addresses = [host]
        except ValueError:
            try:
                infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
                addresses = [info[4][0] for info in infos]
            except OSError as exc:
                raise ValueError("Could not resolve provider host.") from exc
        for addr in addresses:
            if _is_forbidden_ip(addr):
                raise ValueError("Private or link-local provider addresses are not allowed.")
    return url.strip().rstrip("/")
