"""Envelope encryption (AES-256-GCM + HKDF-SHA256) for user provider keys."""

from __future__ import annotations

import base64
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


class SecretBoxError(RuntimeError):
    pass


def _decode_kek(raw: str) -> bytes:
    try:
        padded = raw + "=" * (-len(raw) % 4)
        key = base64.urlsafe_b64decode(padded.encode("ascii"))
    except Exception as exc:  # noqa: BLE001
        raise SecretBoxError("Invalid SOROT_KEK encoding.") from exc
    if len(key) != 32:
        raise SecretBoxError("SOROT_KEK must decode to 32 bytes.")
    return key


def kek_configured() -> bool:
    return bool(os.environ.get("SOROT_KEK"))


def provider_key_aad(user_id: int, purpose: str, provider: str) -> bytes:
    return f"sorot:pk:v1:{user_id}:{purpose}:{provider}".encode("utf-8")


def _derive_data_key(kek_raw: str, version: int) -> bytes:
    kek = _decode_kek(kek_raw)
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=f"sorot-provider-key-v{version}".encode("ascii"),
    )
    return hkdf.derive(kek)


def encrypt_secret(plaintext: str, *, aad: bytes) -> tuple[bytes, bytes, int]:
    kek_raw = os.environ.get("SOROT_KEK")
    if not kek_raw:
        raise SecretBoxError("SOROT_KEK is not configured.")
    version = int(os.environ.get("SOROT_KEK_VERSION") or "1")
    data_key = _derive_data_key(kek_raw, version)
    nonce = os.urandom(12)
    ciphertext = AESGCM(data_key).encrypt(nonce, plaintext.encode("utf-8"), aad)
    return ciphertext, nonce, version


def decrypt_secret(ciphertext: bytes, nonce: bytes, key_version: int, *, aad: bytes) -> str:
    cur_version = int(os.environ.get("SOROT_KEK_VERSION") or "1")
    prev_version = int(os.environ.get("SOROT_KEK_PREVIOUS_VERSION") or "0")
    if key_version == cur_version:
        kek_raw = os.environ.get("SOROT_KEK")
    elif prev_version and key_version == prev_version:
        kek_raw = os.environ.get("SOROT_KEK_PREVIOUS")
    else:
        raise SecretBoxError(f"Unknown KEK version {key_version}.")
    if not kek_raw:
        raise SecretBoxError("Matching KEK is not configured.")
    data_key = _derive_data_key(kek_raw, key_version)
    try:
        plaintext = AESGCM(data_key).decrypt(nonce, ciphertext, aad)
    except InvalidTag as exc:
        raise SecretBoxError("Secret decryption failed.") from exc
    return plaintext.decode("utf-8")


def last4(secret: str) -> str:
    return secret[-4:] if len(secret) >= 4 else secret
