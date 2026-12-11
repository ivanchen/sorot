"""Application settings, read from environment variables (and a local .env file)."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]  # …/backend/app → repo root
load_dotenv(PROJECT_ROOT / ".env")

_DIALECTS = {
    "mysql": "mysql+pymysql",
    "mysql+pymysql": "mysql+pymysql",
}


def build_database_url() -> str:
    """Build a SQLAlchemy URL from DB_* env vars (Laravel-style)."""
    connection = os.environ.get("DB_CONNECTION", "mysql")
    host = os.environ.get("DB_HOST", "127.0.0.1")
    port = os.environ.get("DB_PORT", "3306")
    database = os.environ.get("DB_DATABASE", "sorot")
    username = os.environ.get("DB_USERNAME", "")
    password = os.environ.get("DB_PASSWORD", "")

    dialect = _DIALECTS.get(connection, connection)
    userinfo = quote_plus(username)
    if password:
        userinfo = f"{userinfo}:{quote_plus(password)}"
    return f"{dialect}://{userinfo}@{host}:{port}/{database}"


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_price_table(raw: str | None) -> dict[str, dict[str, float]]:
    if not raw or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    out: dict[str, dict[str, float]] = {}
    for model, prices in parsed.items():
        if isinstance(model, str) and isinstance(prices, dict):
            entry: dict[str, float] = {}
            for key in ("input", "output"):
                if isinstance(prices.get(key), (int, float)):
                    entry[key] = float(prices[key])
            if entry:
                out[model] = entry
    return out


@dataclass(frozen=True)
class Settings:
    database_url: str
    session_secret: str
    seed_username: str | None
    seed_password: str | None
    grokbot_api_key: str | None
    grokbot_username: str | None
    deepseek_api_key: str | None
    deepseek_model: str
    deepseek_base_url: str
    tracing_enabled: bool = True
    trace_store_content: bool = False
    trace_retention_days: int = 90
    price_table: dict[str, dict[str, float]] = field(default_factory=dict)
    judge_model: str = "deepseek-chat"
    eval_regression_threshold: float = 0.03
    injection_guard_enabled: bool = True
    injection_guard_mode: str = "flag"
    rag_enabled: bool = False


def load_settings() -> Settings:
    deepseek_model = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
    return Settings(
        database_url=build_database_url(),
        session_secret=os.environ.get("SESSION_SECRET", "dev-only-change-me"),
        seed_username=os.environ.get("SEED_USERNAME"),
        seed_password=os.environ.get("SEED_PASSWORD"),
        grokbot_api_key=os.environ.get("GROKBOT_API_KEY") or None,
        grokbot_username=os.environ.get("GROKBOT_USERNAME") or None,
        deepseek_api_key=os.environ.get("DEEPSEEK_API_KEY") or None,
        deepseek_model=deepseek_model,
        deepseek_base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        tracing_enabled=_parse_bool(os.environ.get("TRACING_ENABLED"), True),
        trace_store_content=_parse_bool(os.environ.get("TRACE_STORE_CONTENT"), False),
        trace_retention_days=int(os.environ.get("TRACE_RETENTION_DAYS") or "90"),
        price_table=_parse_price_table(os.environ.get("LLM_PRICE_TABLE_JSON")),
        judge_model=os.environ.get("JUDGE_MODEL") or deepseek_model,
        eval_regression_threshold=float(os.environ.get("EVAL_REGRESSION_THRESHOLD") or "0.03"),
        injection_guard_enabled=_parse_bool(os.environ.get("INJECTION_GUARD_ENABLED"), True),
        injection_guard_mode=os.environ.get("INJECTION_GUARD_MODE", "flag"),
        rag_enabled=_parse_bool(os.environ.get("RAG_ENABLED"), False),
    )


settings = load_settings()
