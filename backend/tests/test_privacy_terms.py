"""Tests for Feature 7 (privacy policy, terms, and consent)."""

from app.auth import hash_password
from app.models import User


def test_accept_terms_consent(client, session_factory):
    with session_factory() as db:
        db.add(User(username="consent_user", password_hash=hash_password("pw"), project_description=""))
        db.commit()
    assert client.post("/api/login", json={"username": "consent_user", "password": "pw"}).status_code == 200
    res = client.post("/api/account/consent", json={"terms_version": "2026-12-10"})
    assert res.status_code == 200
    assert res.json()["terms_version"] == "2026-12-10"
