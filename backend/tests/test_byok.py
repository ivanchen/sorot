"""Unit tests for Feature 6 (BYOK encryption and SSRF validation)."""

import base64
import os

import pytest

from app.llm_providers import validate_base_url
from app.secret_box import SecretBoxError, decrypt_secret, encrypt_secret, last4, provider_key_aad


def test_secret_box_round_trip_and_aad_binding(monkeypatch):
    kek = base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")
    monkeypatch.setenv("SOROT_KEK", kek)
    monkeypatch.setenv("SOROT_KEK_VERSION", "1")

    aad = provider_key_aad(1, "llm", "openai")
    ct, nonce, ver = encrypt_secret("sk-test-12345678", aad=aad)
    assert ver == 1
    assert decrypt_secret(ct, nonce, ver, aad=aad) == "sk-test-12345678"
    assert last4("sk-test-12345678") == "5678"

    with pytest.raises(SecretBoxError):
        decrypt_secret(ct, nonce, ver, aad=provider_key_aad(2, "llm", "openai"))


def test_validate_base_url_blocks_ssrf():
    with pytest.raises(ValueError):
        validate_base_url("http://169.254.169.254/latest/meta-data", allow_private=False)
    with pytest.raises(ValueError):
        validate_base_url("https://127.0.0.1/v1", allow_private=False)
    with pytest.raises(ValueError):
        validate_base_url("https://user:pass@api.openai.com/v1", allow_private=False)
    assert validate_base_url("http://127.0.0.1:11434/v1", allow_private=True) == "http://127.0.0.1:11434/v1"
