"""Schema migrations. Stub carries both tables until 企业变更历史 merges."""
from __future__ import annotations

import os

from alembic import context
from sqlalchemy import create_engine

from app.models import Base

config = context.config

target_metadata = Base.metadata


def _url() -> str:
    url = os.environ.get("CRM_HISTORY_DATABASE_URL") or config.get_main_option("sqlalchemy.url")
    if not url:
        raise RuntimeError("CRM_HISTORY_DATABASE_URL not set and alembic.ini has no sqlalchemy.url")
    return url


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
