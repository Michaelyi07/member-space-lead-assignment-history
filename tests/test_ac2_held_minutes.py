"""AC2: held_minutes equals frozen-clock advanced minutes (floor to minute)."""
from __future__ import annotations

import pytest

from app import service
from tests.conftest import FROZEN


@pytest.fixture()
def reassigned_lead(session, org_id, alice_id, bob_id):
    lead = service.create_lead(session, {"company_name": "虚构计时企业"}, "tester", org_id)
    service.assign(session, lead.id, alice_id, "ops")            # T0
    FROZEN.advance_minutes(90)                                   # +90 min
    service.assign(session, lead.id, bob_id, "ops")              # reassign
    FROZEN.advance_minutes(45)                                   # +45 min
    service.recycle(session, lead.id, "ops", reason="退回")       # recycled
    session.commit()
    return lead, alice_id, bob_id


def test_ac2_held_minutes_exact(session, reassigned_lead):
    lead, alice_id, bob_id = reassigned_lead
    segs = service.assignment_history(session, lead.id)
    assert segs[0]["held_minutes"] == 90, f"got {segs[0]['held_minutes']}"
    assert segs[1]["held_minutes"] == 45, f"got {segs[1]['held_minutes']}"


def test_ac2_floor_rounding(session, org_id, alice_id, bob_id):
    """Holding of 90 min 45 s reports 90 (分钟向下取整; round() would give 91)."""
    lead = service.create_lead(session, {"company_name": "虚构取整企业"}, "tester", org_id)
    service.assign(session, lead.id, alice_id, "ops")
    FROZEN.advance_minutes(90)
    FROZEN.set(FROZEN.now().replace(second=45))  # 90.75 min held
    service.recycle(session, lead.id, "ops", reason="退回")
    session.commit()
    segs = service.assignment_history(session, lead.id)
    assert segs[0]["held_minutes"] == 90  # 90.75 -> floor 90 (round would give 91)


def test_ac2_current_segment_counts_upto_now(session, org_id, alice_id):
    lead = service.create_lead(session, {"company_name": "虚构在持企业"}, "tester", org_id)
    service.assign(session, lead.id, alice_id, "ops")
    FROZEN.advance_minutes(120)
    session.commit()
    segs = service.assignment_history(session, lead.id)
    assert len(segs) == 1
    assert segs[0]["end_reason"] == "current"
    assert segs[0]["held_minutes"] == 120


def test_ac2_recycle_then_reassign_chain(session, org_id, alice_id, bob_id):
    """AC1's chain with exact minute accounting: 3 segments 30/60/current."""
    lead = service.create_lead(session, {"company_name": "虚构链路企业"}, "tester", org_id)
    service.assign(session, lead.id, alice_id, "ops")
    FROZEN.advance_minutes(30)
    service.assign(session, lead.id, bob_id, "ops")
    FROZEN.advance_minutes(60)
    service.recycle(session, lead.id, "ops", reason="退回公海")
    FROZEN.advance_minutes(15)
    service.assign(session, lead.id, alice_id, "ops")
    session.commit()
    segs = service.assignment_history(session, lead.id)
    assert [s["held_minutes"] for s in segs] == [30, 60, 0]
    assert [s["end_reason"] for s in segs] == ["reassigned", "recycled", "current"]
