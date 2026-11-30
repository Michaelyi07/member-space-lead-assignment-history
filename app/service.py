"""Lead lifecycle service: every transition writes crm_change history.

Order-verbatim terms (S2-CRM-045): 分配 (assign) / 改派 (reassign) / 跟进
(follow-up) / 退回公海 (recycle) / 判无效 (disqualify) / 合并 (merge);
assignment-history segments end_reason vocabulary: reassigned / recycled /
converted / disqualified / merged / current.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock, field_registry
from .change_log import record_change
from .masking import mask_mobile, mobile_digest, normalize_mobile
from .models import CrmChangeLog, CrmLead

OBJECT_TYPE = "lead"

OWNERSHIP_ACTIONS = frozenset({"assign", "reassign", "recycle", "disqualify", "convert", "merge"})

END_REASON_BY_ACTION = {
    "assign": "reassigned",
    "reassign": "reassigned",
    "recycle": "recycled",
    "disqualify": "disqualified",
    "convert": "converted",
    "merge": "merged",
}


def _lead_state(lead: CrmLead) -> dict:
    """Snapshot of tracked fields for history payloads (mobile masked only)."""
    return {
        "status": lead.status,
        "owner_user_id": str(lead.owner_user_id) if lead.owner_user_id else None,
        "follow_up_due_at": lead.follow_up_due_at.isoformat() if lead.follow_up_due_at else None,
        "initial_score": lead.initial_score,
        "source": lead.source,
        "source_detail": lead.source_detail,
        "company_name": lead.company_name,
        "contact_name": lead.contact_name,
        "mobile": lead.mobile_masked,
        "disqualify_reason": lead.disqualify_reason,
        "company_id": str(lead.company_id) if lead.company_id else None,
        "contact_id": str(lead.contact_id) if lead.contact_id else None,
        "converted_opportunity_id": (
            str(lead.converted_opportunity_id) if lead.converted_opportunity_id else None
        ),
    }


def prepare_mobile(fields: dict) -> dict:
    """Split plaintext mobile input into storage columns; plaintext never stored."""
    out = dict(fields)
    raw = out.pop("mobile", None)
    if raw is not None:
        out["mobile_masked"] = mask_mobile(raw)
        out["mobile_digest"] = mobile_digest(raw)
    return out


def create_lead(session: Session, fields: dict, actor: str, org_id) -> CrmLead:
    """mobile goes through prepare_mobile -> masked+digest columns; the
    tracked-name `mobile` (masked value) enters the create history payload."""
    storage = {k: v for k, v in prepare_mobile(fields).items()
               if k in field_registry.STORAGE_FIELDS}
    lead = CrmLead(org_id=org_id, created_by=actor, **storage)
    session.add(lead)
    session.flush()
    record_change(session, OBJECT_TYPE, lead.id, "create", {}, _lead_state(lead), actor)
    return lead


def _get_live_lead(session: Session, lead_id: uuid.UUID) -> CrmLead | None:
    lead = session.get(CrmLead, lead_id)
    if lead is None or lead.deleted_at is not None:
        return None
    return lead


def assign(session: Session, lead_id: uuid.UUID, owner_user_id, actor: str, reason: str | None = None):
    """分配 (from public pool) or 改派 (owner -> owner); action picked by prior owner."""
    lead = _get_live_lead(session, lead_id)
    if lead is None:
        return None
    before = {"owner_user_id": str(lead.owner_user_id) if lead.owner_user_id else None}
    action = "reassign" if lead.owner_user_id is not None else "assign"
    lead.owner_user_id = owner_user_id
    after = {"owner_user_id": str(owner_user_id) if owner_user_id else None}
    record_change(session, OBJECT_TYPE, lead.id, action, before, after, actor, reason=reason)
    return lead


def follow_up(session: Session, lead_id: uuid.UUID, actor: str, reason: str | None = None,
              follow_up_due_at: datetime | None = None):
    lead = _get_live_lead(session, lead_id)
    if lead is None:
        return None
    before = {"follow_up_due_at": lead.follow_up_due_at.isoformat() if lead.follow_up_due_at else None}
    if follow_up_due_at is not None:
        lead.follow_up_due_at = follow_up_due_at
    after = {"follow_up_due_at": lead.follow_up_due_at.isoformat() if lead.follow_up_due_at else None}
    record_change(session, OBJECT_TYPE, lead.id, "follow_up", before, after, actor, reason=reason)
    return lead


def recycle(session: Session, lead_id: uuid.UUID, actor: str, reason: str | None = None):
    """退回公海."""
    lead = _get_live_lead(session, lead_id)
    if lead is None:
        return None
    before = {"owner_user_id": str(lead.owner_user_id) if lead.owner_user_id else None,
              "status": lead.status}
    lead.owner_user_id = None
    lead.status = "public_pool"
    after = {"owner_user_id": None, "status": lead.status}
    record_change(session, OBJECT_TYPE, lead.id, "recycle", before, after, actor, reason=reason)
    return lead


def disqualify(session: Session, lead_id: uuid.UUID, actor: str, reason: str | None = None,
               disqualify_reason: str | None = None):
    """判无效 (disqualify_reason is order-verbatim)."""
    lead = _get_live_lead(session, lead_id)
    if lead is None:
        return None
    before = {"owner_user_id": str(lead.owner_user_id) if lead.owner_user_id else None,
              "status": lead.status, "disqualify_reason": lead.disqualify_reason}
    lead.owner_user_id = None
    lead.status = "disqualified"
    lead.disqualify_reason = disqualify_reason
    after = {"owner_user_id": None, "status": lead.status,
             "disqualify_reason": lead.disqualify_reason}
    record_change(session, OBJECT_TYPE, lead.id, "disqualify", before, after, actor, reason=reason)
    return lead


def convert(session: Session, lead_id: uuid.UUID, actor: str, opportunity_id, reason: str | None = None):
    lead = _get_live_lead(session, lead_id)
    if lead is None:
        return None
    before = {"owner_user_id": str(lead.owner_user_id) if lead.owner_user_id else None,
              "status": lead.status, "converted_opportunity_id": None}
    lead.owner_user_id = None
    lead.status = "converted"
    lead.converted_opportunity_id = opportunity_id
    after = {"owner_user_id": None, "status": lead.status,
             "converted_opportunity_id": str(opportunity_id)}
    record_change(session, OBJECT_TYPE, lead.id, "convert", before, after, actor, reason=reason)
    return lead


def merge(session: Session, lead_id: uuid.UUID, actor: str, target_lead_id, reason: str | None = None):
    lead = _get_live_lead(session, lead_id)
    if lead is None:
        return None
    before = {"owner_user_id": str(lead.owner_user_id) if lead.owner_user_id else None,
              "status": lead.status}
    lead.owner_user_id = None
    lead.status = "merged"
    after = {"owner_user_id": None, "status": lead.status,
             "merged_into": str(target_lead_id)}
    record_change(session, OBJECT_TYPE, lead.id, "merge", before, after, actor, reason=reason)
    return lead


def update_fields(session: Session, lead_id: uuid.UUID, fields: dict, actor: str,
                  reason: str | None = None) -> CrmLead | None:
    """PATCH of tracked fields; only registered changed fields enter history."""
    lead = _get_live_lead(session, lead_id)
    if lead is None:
        return None
    clean = {k: v for k, v in fields.items() if field_registry.is_tracked(k)}
    prepared = prepare_mobile(clean)
    before_state = _lead_state(lead)
    for k, v in prepared.items():
        setattr(lead, k, v)
    after_state = _lead_state(lead)
    before_diff, after_diff = field_registry.diff_states(before_state, after_state)
    if before_diff or after_diff:
        record_change(session, OBJECT_TYPE, lead.id, "update", before_diff, after_diff, actor,
                      reason=reason)
    return lead


def assignment_history(session: Session, lead_id: uuid.UUID) -> list[dict]:
    """Derive ownership segments from crm_change_log (no separate table).

    Returns [{owner_user_id, from, to, held_minutes, end_reason}] ordered by
    (created_at, seq) — seq keeps same-timestamp writes in insertion order;
    held_minutes is floor of seconds/60 (分钟向下取整).
    """
    rows = session.execute(
        select(CrmChangeLog)
        .where(
            CrmChangeLog.object_type == OBJECT_TYPE,
            CrmChangeLog.object_id == lead_id,
            CrmChangeLog.action.in_(OWNERSHIP_ACTIONS),
        )
        .order_by(CrmChangeLog.created_at.asc(), CrmChangeLog.seq.asc())
    ).scalars().all()

    segments: list[dict] = []
    current: dict | None = None

    def close(seg: dict | None, at: datetime, end_reason: str) -> None:
        if seg is None:
            return
        held = int((at - seg["from"]).total_seconds() // 60)
        if held < 0:
            held = 0
        segments.append({
            "owner_user_id": seg["owner_user_id"],
            "from": seg["from"],
            "to": at,
            "held_minutes": held,
            "end_reason": end_reason,
        })

    for row in rows:
        new_owner = (row.after or {}).get("owner_user_id")
        if row.action in ("assign", "reassign"):
            close(current, row.created_at, END_REASON_BY_ACTION[row.action])
            current = {"owner_user_id": new_owner, "from": row.created_at}
        else:
            # recycle / disqualify / convert / merge all end the open segment
            close(current, row.created_at, END_REASON_BY_ACTION[row.action])
            current = None

    if current is not None:
        now = clock.now()
        held = int((now - current["from"]).total_seconds() // 60)
        if held < 0:
            held = 0
        segments.append({
            "owner_user_id": current["owner_user_id"],
            "from": current["from"],
            "to": None,
            "held_minutes": held,
            "end_reason": "current",
        })
    return segments
