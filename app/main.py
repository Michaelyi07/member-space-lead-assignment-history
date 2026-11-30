"""FastAPI app: two query endpoints + lifecycle writes (stub IAM)."""
from __future__ import annotations

import os
import uuid
from datetime import datetime

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import service
from .db import get_session
from .models import CrmChangeLog, CrmLead

app = FastAPI(title="S2-CRM-045 lead assignment history")

# --- Stub IAM (S2-IAM not merged; swap point documented in README) ---------
STUB_USER_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "stub-ops": ("crm.lead.read", "crm.lead.write"),
    "stub-viewer": ("crm.lead.read",),
    "stub-none": (),
}


def require_permission(code: str):
    def dep(x_user_id: str | None = Header(default=None)) -> str:
        if not x_user_id or x_user_id not in STUB_USER_PERMISSIONS:
            raise HTTPException(status_code=401, detail="unauthenticated")
        if code not in STUB_USER_PERMISSIONS[x_user_id]:
            raise HTTPException(status_code=403, detail="permission_denied")
        return x_user_id
    return dep


class LeadCreate(BaseModel):
    org_id: str
    status: str = "open"
    source: str | None = None
    source_detail: str | None = None
    company_name: str | None = None
    contact_name: str | None = None
    mobile: str | None = None
    initial_score: int | None = None


class LeadPatch(BaseModel):
    """Only registered tracked fields are accepted; unknown fields are dropped."""
    status: str | None = None
    follow_up_due_at: datetime | None = None
    initial_score: int | None = None
    source: str | None = None
    source_detail: str | None = None
    company_name: str | None = None
    contact_name: str | None = None
    mobile: str | None = None
    model_config = {"extra": "forbid"}


class AssignBody(BaseModel):
    owner_user_id: str
    reason: str | None = None


class FollowUpBody(BaseModel):
    follow_up_due_at: datetime | None = None
    reason: str | None = None


class RecycleBody(BaseModel):
    reason: str | None = None


class DisqualifyBody(BaseModel):
    disqualify_reason: str = Field(min_length=1)
    reason: str | None = None


class ConvertBody(BaseModel):
    opportunity_id: str
    reason: str | None = None


class MergeBody(BaseModel):
    target_lead_id: str
    reason: str | None = None


def _uuid_or_422(value: str, name: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=422, detail=f"invalid {name}")


def _live_lead_or_404(session: Session, lead_id: uuid.UUID) -> CrmLead:
    lead = session.get(CrmLead, lead_id)
    if lead is None or lead.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Not Found")
    return lead


@app.get("/api/crm/leads/{lead_id}/assignment-history")
def get_assignment_history(
    lead_id: uuid.UUID,
    actor: str = Depends(require_permission("crm.lead.read")),
    session: Session = Depends(get_session),
):
    _live_lead_or_404(session, lead_id)
    return service.assignment_history(session, lead_id)


@app.get("/api/crm/leads/{lead_id}/history")
def get_history(
    lead_id: uuid.UUID,
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    actor: str = Depends(require_permission("crm.lead.read")),
    session: Session = Depends(get_session),
):
    """Cursor pagination: keyset on (created_at, seq), newest first."""
    _live_lead_or_404(session, lead_id)
    q = select(CrmChangeLog).where(
        CrmChangeLog.object_type == service.OBJECT_TYPE,
        CrmChangeLog.object_id == lead_id,
    )
    if cursor is not None:
        cur_ts, cur_seq = _decode_cursor(cursor)
        q = q.where(
            (CrmChangeLog.created_at, CrmChangeLog.seq) < (cur_ts, cur_seq)
        )
    q = q.order_by(CrmChangeLog.created_at.desc(), CrmChangeLog.seq.desc()).limit(limit + 1)
    rows = session.execute(q).scalars().all()
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        last = rows[-1]
        next_cursor = _encode_cursor(last.created_at, last.seq)
    return {
        "items": [_change_json(r) for r in rows],
        "next_cursor": next_cursor,
    }


@app.post("/api/crm/leads", status_code=201)
def post_lead(
    body: LeadCreate,
    actor: str = Depends(require_permission("crm.lead.write")),
    session: Session = Depends(get_session),
):
    org = _uuid_or_422(body.org_id, "org_id")
    lead = service.create_lead(session, body.model_dump(exclude={"org_id"}), actor, org)
    session.commit()
    return {"id": str(lead.id)}


@app.patch("/api/crm/leads/{lead_id}")
def patch_lead(
    lead_id: uuid.UUID,
    body: LeadPatch,
    actor: str = Depends(require_permission("crm.lead.write")),
    session: Session = Depends(get_session),
):
    lead = service.update_fields(session, lead_id, body.model_dump(exclude_none=True), actor)
    if lead is None:
        raise HTTPException(status_code=404, detail="Not Found")
    session.commit()
    return {"id": str(lead.id), "status": lead.status}


@app.post("/api/crm/leads/{lead_id}/assign")
def post_assign(
    lead_id: uuid.UUID, body: AssignBody,
    actor: str = Depends(require_permission("crm.lead.write")),
    session: Session = Depends(get_session),
):
    lead = service.assign(session, lead_id, _uuid_or_422(body.owner_user_id, "owner_user_id"),
                          actor, body.reason)
    if lead is None:
        raise HTTPException(status_code=404, detail="Not Found")
    session.commit()
    return {"id": str(lead.id), "owner_user_id": body.owner_user_id}


@app.post("/api/crm/leads/{lead_id}/follow-up")
def post_follow_up(
    lead_id: uuid.UUID, body: FollowUpBody,
    actor: str = Depends(require_permission("crm.lead.write")),
    session: Session = Depends(get_session),
):
    lead = service.follow_up(session, lead_id, actor, body.reason, body.follow_up_due_at)
    if lead is None:
        raise HTTPException(status_code=404, detail="Not Found")
    session.commit()
    return {"id": str(lead.id)}


@app.post("/api/crm/leads/{lead_id}/recycle")
def post_recycle(
    lead_id: uuid.UUID, body: RecycleBody,
    actor: str = Depends(require_permission("crm.lead.write")),
    session: Session = Depends(get_session),
):
    lead = service.recycle(session, lead_id, actor, body.reason)
    if lead is None:
        raise HTTPException(status_code=404, detail="Not Found")
    session.commit()
    return {"id": str(lead.id), "status": lead.status}


@app.post("/api/crm/leads/{lead_id}/disqualify")
def post_disqualify(
    lead_id: uuid.UUID, body: DisqualifyBody,
    actor: str = Depends(require_permission("crm.lead.write")),
    session: Session = Depends(get_session),
):
    lead = service.disqualify(session, lead_id, actor, body.reason, body.disqualify_reason)
    if lead is None:
        raise HTTPException(status_code=404, detail="Not Found")
    session.commit()
    return {"id": str(lead.id), "status": lead.status}


@app.post("/api/crm/leads/{lead_id}/convert")
def post_convert(
    lead_id: uuid.UUID, body: ConvertBody,
    actor: str = Depends(require_permission("crm.lead.write")),
    session: Session = Depends(get_session),
):
    lead = service.convert(session, lead_id, actor,
                           _uuid_or_422(body.opportunity_id, "opportunity_id"), body.reason)
    if lead is None:
        raise HTTPException(status_code=404, detail="Not Found")
    session.commit()
    return {"id": str(lead.id), "status": lead.status}


@app.post("/api/crm/leads/{lead_id}/merge")
def post_merge(
    lead_id: uuid.UUID, body: MergeBody,
    actor: str = Depends(require_permission("crm.lead.write")),
    session: Session = Depends(get_session),
):
    lead = service.merge(session, lead_id, actor,
                         _uuid_or_422(body.target_lead_id, "target_lead_id"), body.reason)
    if lead is None:
        raise HTTPException(status_code=404, detail="Not Found")
    session.commit()
    return {"id": str(lead.id), "status": lead.status}


# --- helpers ---------------------------------------------------------------

def _change_json(r: CrmChangeLog) -> dict:
    return {
        "id": str(r.id),
        "object_type": r.object_type,
        "object_id": str(r.object_id),
        "action": r.action,
        "before": r.before,
        "after": r.after,
        "actor": r.actor,
        "reason": r.reason,
        "operation_id": r.operation_id,
        "created_at": r.created_at.isoformat(),
    }


def _encode_cursor(ts: datetime, seq: int) -> str:
    import base64
    raw = f"{ts.isoformat()}|{seq}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, int]:
    import base64
    try:
        pad = "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(cursor + pad).decode("utf-8")
        ts_s, seq_s = raw.rsplit("|", 1)
        return datetime.fromisoformat(ts_s), int(seq_s)
    except Exception:
        raise HTTPException(status_code=422, detail="invalid cursor")
