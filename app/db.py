"""Database session wiring. URL comes from env only (no hard-coded creds)."""
from __future__ import annotations

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

_engine = None
_SessionLocal = None


def get_engine():
    global _engine, _SessionLocal
    if _engine is None:
        url = os.environ.get("CRM_HISTORY_DATABASE_URL")
        if not url:
            raise RuntimeError(
                "CRM_HISTORY_DATABASE_URL is not set "
                "(example: postgresql+psycopg2://user:pass@host:5433/db)"
            )
        _engine = create_engine(url, pool_pre_ping=True)
        _SessionLocal = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False)
    return _engine


def get_session():
    """FastAPI dependency: generator form so every request session is closed."""
    get_engine()
    s = _SessionLocal()
    try:
        yield s
    finally:
        s.close()
