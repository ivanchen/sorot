"""Application settings, read from environment variables (and a local .env file)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    database_url: str
    session_secret: str
    seed_username: str | None
    seed_password: str | None
    deepseek_api_key: str | None
    deepseek_model: str
    deepseek_base_url: str


def load_settings() -> Settings:
    return Settings(
        database_url=os.environ.get(
            "DATABASE_URL", "mysql+pymysql://paper_audit:paper_audit@localhost:3306/paper_audit"
        ),
        session_secret=os.environ.get("SESSION_SECRET", "dev-only-change-me"),
        seed_username=os.environ.get("SEED_USERNAME"),
        seed_password=os.environ.get("SEED_PASSWORD"),
        deepseek_api_key=os.environ.get("DEEPSEEK_API_KEY") or None,
        deepseek_model=os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
        deepseek_base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
    )


settings = load_settings()
