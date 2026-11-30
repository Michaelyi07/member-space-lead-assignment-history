"""AC3: plaintext mobile never retrievable from history (or lead row)."""
from __future__ import annotations

import json

from app import field_registry
from app import service
from app.masking import mask_mobile, mobile_digest

PLAINTEXT = "13800138000"


def seeded_lead(session, org_id, alice_id):
    lead = service.create_lead(
        session,
        {"company_name": "虚构脱敏企业", "contact_name": "张三", "mobile": PLAINTEXT,
         "source": "展会"},
        "tester", org_id,
    )
    service.assign(session, lead.id, alice_id, "ops")
    session.commit()
    return lead


def test_ac3_no_plaintext_in_any_change_row(session, org_id, alice_id):
    from sqlalchemy import select
    from app.models import CrmChangeLog

    lead = seeded_lead(session, org_id, alice_id)
    # extra writes that touch mobile-bearing payloads
    service.update_fields(session, lead.id, {"mobile": "13900139000"}, "ops")
    session.commit()

    rows = session.execute(select(CrmChangeLog)).scalars().all()
    assert rows, "expected change rows"
    for r in rows:
        blob = json.dumps({"before": r.before, "after": r.after}, ensure_ascii=False)
        assert PLAINTEXT not in blob, f"plaintext mobile leaked in {r.action}: {blob}"
        assert "13900139000" not in blob


def test_ac3_no_plaintext_in_lead_storage(session, org_id, alice_id):
    from sqlalchemy import text as sql_text

    lead = seeded_lead(session, org_id, alice_id)
    row = session.execute(
        sql_text("SELECT * FROM crm_lead WHERE id = :i"), {"i": str(lead.id)}
    ).mappings().first()
    blob = json.dumps({k: (v.isoformat() if hasattr(v, "isoformat") else str(v))
                       for k, v in row.items()}, ensure_ascii=False)
    assert PLAINTEXT not in blob, "plaintext mobile found in crm_lead row"
    assert row["mobile_masked"] == mask_mobile(PLAINTEXT) == "138****8000"
    assert row["mobile_digest"] == mobile_digest(PLAINTEXT)


def test_ac3_masked_value_still_in_history(session, org_id, alice_id):
    """The masked value (order-registered field `mobile`) IS in history."""
    lead = seeded_lead(session, org_id, alice_id)
    segs_rows = service.assignment_history(session, lead.id)
    assert segs_rows  # flow wrote ownership history
    from sqlalchemy import select
    from app.models import CrmChangeLog
    rows = session.execute(
        select(CrmChangeLog).where(CrmChangeLog.action == "create")
    ).scalars().all()
    assert any(r.after.get("mobile") == "138****8000" for r in rows)


def test_ac3_hmac_key_required(session, org_id, monkeypatch):
    monkeypatch.delenv("CRM_HISTORY_HMAC_KEY", raising=False)
    try:
        mobile_digest(PLAINTEXT)
    except RuntimeError:
        return
    raise AssertionError("mobile_digest must fail closed without CRM_HISTORY_HMAC_KEY")


def test_ac3_digest_is_deterministic_and_keyed(session, org_id, monkeypatch):
    monkeypatch.setenv("CRM_HISTORY_HMAC_KEY", "key-one-fabricated")
    d1 = mobile_digest(PLAINTEXT)
    monkeypatch.setenv("CRM_HISTORY_HMAC_KEY", "key-two-fabricated")
    d2 = mobile_digest(PLAINTEXT)
    monkeypatch.setenv("CRM_HISTORY_HMAC_KEY", "key-one-fabricated")
    d3 = mobile_digest(PLAINTEXT)
    assert d1 == d3 and d1 != d2, "HMAC digest must depend on the key"
    assert len(d1) == 64


def test_ac3_registry_only_tracked_fields():
    assert "mobile" in field_registry.TRACKED_FIELDS
    assert "mobile_masked" not in field_registry.TRACKED_FIELDS
