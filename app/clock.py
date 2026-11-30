"""Injectable UTC clock (frozen-time tests patch app.clock.now_fn)."""
from __future__ import annotations

from datetime import datetime, timezone


def _real_now() -> datetime:
    return datetime.now(timezone.utc)


now_fn = _real_now


def now() -> datetime:
    return now_fn()


def install(fn) -> None:
    global now_fn
    now_fn = fn


def reset() -> None:
    global now_fn
    now_fn = _real_now
