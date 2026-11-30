"""HTTP layer: both query endpoints, permission code, cursor pagination."""
from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app import service
from app.main import app
from tests.conftest import FROZEN


@pytest.fixture()
def client(engine):
    from app.db import get_engine  # engine wired by conftest env
    get_engine()
    return TestClient(app, headers={"X-User-Id": "stub-viewer"})


def seeded(client, org_id):
    r = client.post("/api/crm/leads", headers={"X-User-Id": "stub-ops"}, json={
        "org_id": str(org_id), "company_name": "虚构接口企业",
        "contact_name": "李四", "mobile": "13811112222", "source": "转介绍",
    })
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_history_endpoint_pagination(client, session, org_id, alice_id):
    lead_id = seeded(client, org_id)
    for i in range(5):
        service.assign(session, uuid.UUID(lead_id), alice_id, "ops", reason=f"第{i}次改派")
        FROZEN.advance_minutes(10)
        service.assign(session, uuid.UUID(lead_id), alice_id, "ops")
        FROZEN.advance_minutes(10)
        service.recycle(session, uuid.UUID(lead_id), "ops", reason="循环")
        FROZEN.advance_minutes(10)
    session.commit()

    r = client.get(f"/api/crm/leads/{lead_id}/history?limit=3")
    assert r.status_code == 200
    body = r.json()
    assert len(body["items"]) == 3
    assert body["next_cursor"] is not None
    # newest first ordering
    ts = [it["created_at"] for it in body["items"]]
    assert ts == sorted(ts, reverse=True)

    # walk pages; total rows must equal all change rows written
    seen, cursor, pages = [], body["next_cursor"], 1
    while cursor and pages <= 10:
        r2 = client.get(f"/api/crm/leads/{lead_id}/history?limit=3&cursor={cursor}")
        assert r2.status_code == 200
        b2 = r2.json()
        seen.extend(it["id"] for it in b2["items"])
        cursor = b2["next_cursor"]
        pages += 1
    assert len(seen) == len(set(seen)), "cursor pagination must not repeat rows"

    r_all = client.get(f"/api/crm/leads/{lead_id}/history?limit=100")
    assert len(r_all.json()["items"]) == 16  # 1 create + 5*(2 assign + 1 recycle)


def test_history_limit_bounds(client, session, org_id):
    lead_id = seeded(client, org_id)
    assert client.get(f"/api/crm/leads/{lead_id}/history?limit=0").status_code == 422
    assert client.get(f"/api/crm/leads/{lead_id}/history?limit=101").status_code == 422
    assert client.get(f"/api/crm/leads/{lead_id}/history?limit=100").status_code == 200
    assert client.get(f"/api/crm/leads/{lead_id}/history").status_code == 200  # default 20


def test_assignment_history_endpoint_shape(client, session, org_id, alice_id, bob_id):
    lead_id = seeded(client, org_id)
    service.assign(session, uuid.UUID(lead_id), alice_id, "ops")
    FROZEN.advance_minutes(30)
    service.assign(session, uuid.UUID(lead_id), bob_id, "ops")
    FROZEN.advance_minutes(45)
    service.recycle(session, uuid.UUID(lead_id), "ops", reason="公海")
    FROZEN.advance_minutes(20)
    service.assign(session, uuid.UUID(lead_id), alice_id, "ops")
    session.commit()

    r = client.get(f"/api/crm/leads/{lead_id}/assignment-history")
    assert r.status_code == 200
    segs = r.json()
    assert len(segs) == 3
    assert [s["end_reason"] for s in segs] == ["reassigned", "recycled", "current"]
    assert segs[0]["held_minutes"] == 30 and segs[1]["held_minutes"] == 45
    for s in segs:
        assert set(s.keys()) == {"owner_user_id", "from", "to", "held_minutes", "end_reason"}


def test_permission_code_enforced(client, session, org_id):
    bare = TestClient(app)  # no default identity header
    lead_id = seeded(client, org_id)
    # unauthenticated -> 401
    assert bare.get(f"/api/crm/leads/{lead_id}/history").status_code == 401
    assert bare.get(f"/api/crm/leads/{lead_id}/assignment-history").status_code == 401
    # authenticated but missing permission code -> 403 permission_denied
    r = bare.get(f"/api/crm/leads/{lead_id}/history", headers={"X-User-Id": "stub-none"})
    assert r.status_code == 403 and r.json()["detail"] == "permission_denied"
    # viewer role has crm.lead.read -> 200 on both read endpoints
    assert client.get(f"/api/crm/leads/{lead_id}/history").status_code == 200
    assert client.get(f"/api/crm/leads/{lead_id}/assignment-history").status_code == 200


def test_unknown_lead_404_identical_body(client, org_id):
    missing = uuid.uuid4()
    r1 = client.get(f"/api/crm/leads/{missing}/history", headers={"X-User-Id": "stub-viewer"})
    r2 = client.get(f"/api/crm/leads/{missing}/assignment-history",
                    headers={"X-User-Id": "stub-viewer"})
    assert r1.status_code == 404 and r2.status_code == 404
    assert r1.json() == r2.json() == {"detail": "Not Found"}


def test_reason_recorded_verbatim(client, session, org_id, alice_id):
    lead_id = seeded(client, org_id)
    service.assign(session, uuid.UUID(lead_id), alice_id, "ops", reason="区域调整·华东")
    FROZEN.advance_minutes(5)
    service.recycle(session, uuid.UUID(lead_id), "ops", reason="60天未跟进")
    session.commit()
    r = client.get(f"/api/crm/leads/{lead_id}/history", headers={"X-User-Id": "stub-viewer"})
    reasons = {it["reason"] for it in r.json()["items"]}
    assert "区域调整·华东" in reasons and "60天未跟进" in reasons
