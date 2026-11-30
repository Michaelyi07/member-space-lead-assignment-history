"""Test fixtures: real PostgreSQL 16 via alembic (no create_all anywhere).

DB-free tests run without a server; DB fixtures create the test database and
run alembic migrations on first use. Clock is frozen at module scope so
held_minutes assertions are deterministic.
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "app"))

os.environ.setdefault("CRM_HISTORY_HMAC_KEY", "test-hmac-key-fabricated-not-a-real-secret")
TEST_DB = "crm_history_2888_test"

# Frozen clock: everything happens at these deterministic instants.
T0 = datetime(2026, 12, 1, 9, 0, 0, tzinfo=timezone.utc)


class FrozenClock:
    def __init__(self):
        self._now = T0

    def advance_minutes(self, minutes: int) -> None:
        from datetime import timedelta
        self._now = self._now + timedelta(minutes=minutes)

    def set(self, dt: datetime) -> None:
        self._now = dt

    def now(self) -> datetime:
        return self._now


FROZEN = FrozenClock()


@pytest.fixture(scope="session", autouse=True)
def frozen_clock():
    from app import clock as clock_mod
    clock_mod.install(FROZEN.now)
    yield FROZEN
    clock_mod.reset()


def _base_url() -> str:
    base = os.environ.get("CRM_HISTORY_TEST_BASE_URL")
    if not base:
        raise RuntimeError(
            "CRM_HISTORY_TEST_BASE_URL is not set "
            "(example: postgresql+psycopg2://postgres:postgres@127.0.0.1:5433/postgres)"
        )
    return base


@pytest.fixture(scope="session")
def migrated_database():
    from sqlalchemy.engine.url import make_url
    base = make_url(_base_url())
    admin = create_engine(base.render_as_string(hide_password=False), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": TEST_DB}
        ).first()
        if exists:
            conn.execute(text("DROP DATABASE " + TEST_DB))
        conn.execute(text("CREATE DATABASE " + TEST_DB))
    admin.dispose()

    url = base.set(database=TEST_DB).render_as_string(hide_password=False)
    os.environ["CRM_HISTORY_DATABASE_URL"] = url
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    command.upgrade(cfg, "head")
    yield url


@pytest.fixture()
def engine(migrated_database):
    eng = create_engine(migrated_database)
    yield eng
    eng.dispose()


@pytest.fixture()
def clean_tables(engine):
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE crm_change_log, crm_lead CASCADE"))
    yield engine


@pytest.fixture()
def session(clean_tables):
    from sqlalchemy.orm import Session
    with Session(clean_tables) as s:
        yield s


@pytest.fixture()
def org_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture()
def alice_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture()
def bob_id() -> uuid.UUID:
    return uuid.uuid4()
