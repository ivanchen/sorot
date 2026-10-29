"""Create or update the login account from SEED_USERNAME / SEED_PASSWORD.

Usage: uv run python -m paper_audit.seed
"""

import sys

from sqlalchemy import select

from paper_audit.auth import hash_password
from paper_audit.config import settings
from paper_audit.db import SessionLocal
from paper_audit.models import User


def seed_user(username: str, password: str) -> str:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))
        if user is None:
            db.add(User(username=username, password_hash=hash_password(password), project_description=""))
            action = "created"
        else:
            user.password_hash = hash_password(password)
            action = "updated"
        db.commit()
    return action


def main() -> int:
    if not settings.seed_username or not settings.seed_password:
        print("Set SEED_USERNAME and SEED_PASSWORD in .env first.", file=sys.stderr)
        return 1
    action = seed_user(settings.seed_username, settings.seed_password)
    print(f"User '{settings.seed_username}' {action}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
