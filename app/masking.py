"""Mobile masking + HMAC digest.

Rule: mobile is stored as a masked value plus an HMAC-SHA256 digest.
Plaintext mobile never reaches the database or the change history.
The HMAC key is read from the environment variable CRM_HISTORY_HMAC_KEY
only (never hard-coded). Masking rule alignment point: the contacts work
order defines the canonical rule; until it merges, this module is the
single implementation and README marks the alignment swap point.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
from hashlib import sha256

_KEEP_HEAD = 3
_KEEP_TAIL = 4


def normalize_mobile(raw: str | None) -> str:
    s = re.sub(r"[\s\-()]", "", raw or "")
    if s.startswith("+86"):
        s = s[3:]
    return s


def mask_mobile(raw: str | None) -> str:
    s = normalize_mobile(raw)
    if not s:
        return ""
    if len(s) >= 8:
        return s[:_KEEP_HEAD] + "****" + s[-_KEEP_TAIL:]
    return "*" * len(s)


def _key() -> bytes:
    v = os.environ.get("CRM_HISTORY_HMAC_KEY")
    if not v:
        raise RuntimeError(
            "CRM_HISTORY_HMAC_KEY is not set; mobile HMAC digest requires it"
        )
    return v.encode("utf-8")


def mobile_digest(raw: str | None) -> str:
    return hmac.new(_key(), normalize_mobile(raw).encode("utf-8"), sha256).hexdigest()
