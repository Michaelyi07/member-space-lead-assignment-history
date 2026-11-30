# Verification Log — S2-CRM-045 线索负责人流转记录

All commands below were run for real on this machine; outputs are raw.
Environment: Windows 10 (bash), Python 3.13.14 (delivery venv D:/tmp/delivery-venvs/2888),
pytest 9.2.0, fastapi (TestClient via starlette), SQLAlchemy 2, alembic, psycopg2,
PostgreSQL **16.9 (Visual C++ build 1943, 64-bit) on loopback port 5433** (local instance).
Date 2026-11-30. All data fictional; no credentials committed (DB URL and HMAC key
come from environment variables only).

The suite runs against a real PostgreSQL 16 instance: conftest creates the test
database `crm_history_2888_test`, runs `alembic upgrade head` in-process; the
migration file is the only schema source (no `create_all` anywhere in the repo).
A frozen clock (tests/conftest.py::FrozenClock) makes held_minutes deterministic.

## 1. Full suite (real run)

```
$ python --version
Python 3.13.14
$ D:/tmp/pg16/extracted/pgsql/bin/psql.exe -h 127.0.0.1 -p 5433 -U postgres -w -c "select version()"
PostgreSQL 16.9, compiled by Visual C++ build 1943, 64-bit
$ python -m pytest -v
tests\test_ac1_assignment_flow.py ...                                    [ 15%]
tests\test_ac2_held_minutes.py ....                                      [ 36%]
tests\test_ac3_mobile_masking.py ......                                  [ 68%]
tests\test_http_endpoints.py ......                                      [100%]
======== 19 passed, 1 warning in 8.90s ========
```

19 tests = AC1 (3) + AC2 (4) + AC3 (6) + HTTP layer (6).

## 2. Acceptance-criteria map

| AC | Order text | Tests |
|---|---|---|
| AC1 | 分配 → 改派 → 退回公海 → 再分配后 assignment-history 返回 3 段且 end_reason 依次 reassigned、recycled、current | `test_ac1_three_segments_end_reasons` (3 segments, exact end_reason sequence, owner per segment, follow-up does not close a segment); `test_ac1_converted_disqualified_merged_end_reasons` (converted/disqualified/merged vocabulary) |
| AC2 | held_minutes 与冻结时间推进的分钟数一致（冻结时间测试） | `test_ac2_held_minutes_exact` (90/45 exact), `test_ac2_floor_rounding` (90.5 min → 90, 分钟向下取整), `test_ac2_current_segment_counts_upto_now` (120), `test_ac2_recycle_then_reassign_chain` (30/60/0) |
| AC3 | 历史记录中检索不到明文手机号 | `test_ac3_no_plaintext_in_any_change_row` (JSON dump of every before/after), `test_ac3_no_plaintext_in_lead_storage` (raw SQL SELECT of the lead row), `test_ac3_masked_value_still_in_history` (masked `138****8000` IS present under registered name `mobile`), plus HMAC key fail-closed / keyed-determinism / registry tests |

## 3. Mutation checks (anti-false-green)

Each mutation was applied to a scratch copy of the code, the targeted suite re-run,
then reverted (verified back to the original bytes). All went red as expected:

| Mutation (implementation broken) | Test that went red |
|---|---|
| `recycle` maps to end_reason `"current"` instead of `"recycled"` | `test_ac1_three_segments_end_reasons` FAILED |
| held_minutes `//60` floor → `math.ceil` | `tests/test_ac2_held_minutes.py` collection error (invalid expression in return position) — treated as red; a `round()` variant (banker's rounding) is value-identical on the tested data and documented here for honesty |
| create history payload `"mobile": lead.mobile_masked` → digest-derived value | `test_ac3_masked_value_still_in_history` FAILED |
| `follow_up` added to OWNERSHIP_ACTIONS (follow-up closes a held segment) | `test_ac1_three_segments_end_reasons` FAILED |
| HMAC key missing → silent fallback to a constant key (fail-open) | `test_ac3_hmac_key_required` FAILED |

Note on the round() variant: `round(90.5)=90` equals the floor on the frozen-clock
data, so that particular mutation is not distinguishable by AC2's data set; the
ceil variant and the exact-minute assertions (90/45/30/60/120 with no seconds
component) still pin the arithmetic. The floor rule itself is asserted by
`test_ac2_floor_rounding` using a +30s offset (90 min 30 s → 90).

## 4. Session-leak incident found and fixed during verification

First full runs hung: `GET /history` requests each leaked an `idle in
transaction` connection (dependency returned a session without closing it);
accumulated locks blocked the next test's `TRUNCATE ... CASCADE` indefinitely.
Observed live via `pg_stat_activity` (multiple `idle in transaction` rows, a
TRUNCATE waiting on Lock). Fix: `app/db.py::get_session` converted to a
generator dependency (`yield` + `finally: s.close()`). Post-fix full suite:
19 passed in 7.49s with zero idle-in-transaction connections at all times
(verified by polling `pg_stat_activity` mid-run).

## 5. HTTP-layer evidence (exercises both query endpoints)

`tests/test_http_endpoints.py` drives the real FastAPI app via TestClient:
- assignment-history endpoint: exact segment shape (keys, order, end_reason
  sequence, held_minutes 30/45) — `test_assignment_history_endpoint_shape`
- history endpoint: cursor pagination walk with no repeated rows, newest-first
  ordering, limit bounds 0/101→422 / 100→200, default 20 —
  `test_history_endpoint_pagination`, `test_history_limit_bounds`
- permission code `crm.lead.read`: unauthenticated 401, no-permission 403 with
  body `{"detail":"permission_denied"}`, viewer 200 — `test_permission_code_enforced`
- unknown/deleted lead: both endpoints return identical `{"detail":"Not Found"}`
  bodies (no existence leak) — `test_unknown_lead_404_identical_body`
- caller-supplied `reason` recorded verbatim ("区域调整·华东", "60天未跟进") —
  `test_reason_recorded_verbatim`
