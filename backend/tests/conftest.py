"""Tests run against in-memory SQLite so they don't need MySQL."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from paper_audit.auth import hash_password
from paper_audit.db import Base, get_db
from paper_audit.main import app
from paper_audit.models import User
from paper_audit import pdf_storage

TEST_PASSWORD = "test-password-123"


@pytest.fixture
def pdf_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf_storage, "PDF_DIR", tmp_path)


@pytest.fixture(autouse=True)
def _isolate_pdf_storage(pdf_dir):
    yield


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    yield factory
    engine.dispose()


@pytest.fixture
def client(session_factory):
    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with session_factory() as db:
        db.add_all(
            [
                User(username="alice", password_hash=hash_password(TEST_PASSWORD), project_description=""),
                User(username="bob", password_hash=hash_password(TEST_PASSWORD), project_description=""),
            ]
        )
        db.commit()
    yield TestClient(app)
    app.dependency_overrides.clear()


def login(client: TestClient, username: str = "alice") -> None:
    response = client.post("/api/login", json={"username": username, "password": TEST_PASSWORD})
    assert response.status_code == 200
