"""线索字段注册 (tracked-field registration, order-verbatim names).

The 13 tracked field names below are copied verbatim from the order text
(S2-CRM-045): status、owner_user_id、follow_up_due_at、initial_score、
source、source_detail、company_name、contact_name、mobile、
disqualify_reason、company_id、contact_id、converted_opportunity_id.
Only registered fields enter crm_change_log payloads. mobile never stores
plaintext: it is persisted as mobile_masked + mobile_digest, and change
payloads carry the masked value under the registered name `mobile`.
"""
from __future__ import annotations

TRACKED_FIELDS: tuple[str, ...] = (
    "status",
    "owner_user_id",
    "follow_up_due_at",
    "initial_score",
    "source",
    "source_detail",
    "company_name",
    "contact_name",
    "mobile",
    "disqualify_reason",
    "company_id",
    "contact_id",
    "converted_opportunity_id",
)
TRACKED_SET = frozenset(TRACKED_FIELDS)

# Physical storage columns on crm_lead (mobile is split, never plaintext).
STORAGE_FIELDS: tuple[str, ...] = (
    "status",
    "owner_user_id",
    "follow_up_due_at",
    "initial_score",
    "source",
    "source_detail",
    "company_name",
    "contact_name",
    "mobile_masked",
    "mobile_digest",
    "disqualify_reason",
    "company_id",
    "contact_id",
    "converted_opportunity_id",
)

# Fields only writable through their lifecycle endpoints (not PATCH/create).
LIFECYCLE_ONLY_FIELDS = frozenset(
    {"status", "owner_user_id", "disqualify_reason", "converted_opportunity_id"}
)


def is_tracked(name: str) -> bool:
    return name in TRACKED_SET


def diff_states(before: dict, after: dict) -> tuple[dict, dict]:
    """Keep only registered fields whose value actually changed."""
    b: dict = {}
    a: dict = {}
    for k in TRACKED_FIELDS:
        vb = before.get(k)
        va = after.get(k)
        if vb != va:
            b[k] = vb
            a[k] = va
    return b, a
