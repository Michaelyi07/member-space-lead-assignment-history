"""crm_change_log stub — order-verbatim signature from S2-CRM-045:

    record_change(session, object_type, object_id, action, before, after,
                  actor, reason=None, operation_id=None)

Provided by the 企业变更历史 work order; until it merges, this stub is the
write path. Swap point: replace this module with the real implementation
(same signature; callers unchanged).
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from . import clock
from .models import CrmChangeLog


def record_change(
    session: Session,
    object_type: str,
    object_id: uuid.UUID,
    action: str,
    before: dict,
    after: dict,
    actor: str,
    reason: str | None = None,
    operation_id: str | None = None,
) -> CrmChangeLog:
    row = CrmChangeLog(
        id=uuid.uuid4(),
        object_type=object_type,
        object_id=object_id,
        action=action,
        before=before or {},
        after=after or {},
        actor=actor,
        reason=reason,
        operation_id=operation_id,
        created_at=clock.now(),
    )
    session.add(row)
    return row
