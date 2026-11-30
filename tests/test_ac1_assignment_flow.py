"""AC1: 分配 → 改派 → 退回公海 → 再分配 yields exactly 3 segments with
end_reason reassigned / recycled / current (order-verbatim assertions)."""
from __future__ import annotations

import uuid

from app import service


def test_ac1_three_segments_end_reasons(session, org_id, alice_id, bob_id):
    lead = service.create_lead(session, {"company_name": "虚构测试企业A"}, "tester", org_id)
    session.commit()

    service.assign(session, lead.id, alice_id, "ops")          # 分配
    session.commit()
    service.assign(session, lead.id, bob_id, "ops", reason="区域调整")  # 改派
    session.commit()
    service.recycle(session, lead.id, "ops", reason="60天未跟进")       # 退回公海
    session.commit()
    service.assign(session, lead.id, alice_id, "ops")          # 再分配
    session.commit()
    # a follow-up action must NOT close the current segment
    service.follow_up(session, lead.id, "ops", reason="例行跟进")
    session.commit()

    segs = service.assignment_history(session, lead.id)
    assert len(segs) == 3, f"expected 3 segments, got {len(segs)}: {segs}"
    assert [s["end_reason"] for s in segs] == ["reassigned", "recycled", "current"]

    # segment owners match the transitions
    assert segs[0]["owner_user_id"] == str(alice_id)
    assert segs[1]["owner_user_id"] == str(bob_id)
    assert segs[2]["owner_user_id"] == str(alice_id)

    # open segment has no end timestamp
    assert segs[2]["to"] is None


def test_ac1_converted_disqualified_merged_end_reasons(session, org_id, alice_id):
    """Vocabulary coverage: converted / disqualified / merged end_reasons."""
    lead = service.create_lead(session, {"company_name": "虚构测试企业B"}, "tester", org_id)
    service.assign(session, lead.id, alice_id, "ops")
    session.commit()
    service.disqualify(session, lead.id, "ops", reason="无资质",
                       disqualify_reason="行业不符")
    session.commit()
    segs = service.assignment_history(session, lead.id)
    assert [s["end_reason"] for s in segs] == ["disqualified"]

    lead2 = service.create_lead(session, {"company_name": "虚构测试企业C"}, "tester", org_id)
    service.assign(session, lead2.id, alice_id, "ops")
    service.convert(session, lead2.id, "ops", uuid.uuid4(), reason="签约")
    session.commit()
    segs2 = service.assignment_history(session, lead2.id)
    assert [s["end_reason"] for s in segs2] == ["converted"]

    lead3 = service.create_lead(session, {"company_name": "虚构测试企业D"}, "tester", org_id)
    service.assign(session, lead3.id, alice_id, "ops")
    service.merge(session, lead3.id, "ops", uuid.uuid4(), reason="重复录入")
    session.commit()
    segs3 = service.assignment_history(session, lead3.id)
    assert [s["end_reason"] for s in segs3] == ["merged"]


def test_ac1_untracked_lead_returns_empty(session, org_id):
    lead = service.create_lead(session, {"company_name": "虚构测试企业E"}, "tester", org_id)
    session.commit()
    segs = service.assignment_history(session, lead.id)
    assert segs == []
