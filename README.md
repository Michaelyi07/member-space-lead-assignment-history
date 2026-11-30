# S2-CRM-045 — 线索负责人流转记录：线索字段留痕与持有时长统计

线索对象接入通用变更历史：跟踪字段注册、`crm_change_log` 留痕、负责人持有段推导、两个查询接口。所有数据虚构，不含真实个人信息或企业信息，不含客户名称。

## 交付物（对照订单）

| 订单交付物 | 本仓库位置 |
|---|---|
| 线索字段注册 | `app/field_registry.py`（13 个跟踪字段逐字对照订单原文） |
| 流转记录推导函数 | `app/service.py::assignment_history`（从 `crm_change_log` 推导，无独立持有表） |
| 两个查询接口 | `app/main.py`：`GET /api/crm/leads/{id}/assignment-history`、`GET /api/crm/leads/{id}/history` |
| pytest 用例 | `tests/`（AC1/AC2/AC3 + HTTP 层 + 变体试验） |
| README | 本文件 |

## 运行环境

Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16（订单统一技术约定）。

自包含启动（零手工配置，一条命令起 PG16）：

```bash
docker compose up -d          # 起 PostgreSQL 16 @ localhost:5433（postgres/postgres）
export CRM_HISTORY_DATABASE_URL='postgresql+psycopg2://postgres:postgres@127.0.0.1:5433/crm_history_2888'
export CRM_HISTORY_HMAC_KEY='<任意非空字符串，本仓库不含任何真实密钥>'
export CRM_HISTORY_TEST_BASE_URL='postgresql+psycopg2://postgres:postgres@127.0.0.1:5433/postgres'
pip install -r requirements.txt
python -m pytest -v
```

测试套件对真实 PostgreSQL 16 运行：conftest 创建测试库 `crm_history_2888_test`、跑 `alembic upgrade head`（迁移是唯一 schema 来源，仓库内无 `create_all`）。冻结时钟（`tests/conftest.py::FrozenClock`）保证 `held_minutes` 断言确定性。

## 两个查询接口

### `GET /api/crm/leads/{id}/assignment-history`

权限码 `crm.lead.read`。从 `crm_change_log` 推导持有段，按时间排序：

```json
[{"owner_user_id": "...", "from": "...", "to": "...", "held_minutes": 90, "end_reason": "reassigned"}]
```

- `end_reason` 词表（订单原文）：`reassigned` / `recycled` / `converted` / `disqualified` / `merged` / `current`（仍在持有）
- `held_minutes` 按分钟向下取整；`current` 段 `to=null`，计时到当前时刻
- 六类动作全部写历史：分配(assign)/改派(reassign)/跟进(follow_up)/退回公海(recycle)/判无效(disqualify)/合并(merge)；跟进不关闭持有段（不改变负责人）

### `GET /api/crm/leads/{id}/history`

权限码 `crm.lead.read`。游标分页（keyset on `(created_at, id)`，新→旧），`limit` 默认 20、最大 100（0/101 → 422）。

## 手机号脱敏（订单原文规则）

`mobile` 只存脱敏值 + HMAC-SHA256 摘要：`138****8000` + 64 位 hex。明文手机号不落库、不进 `before/after`。密钥只读环境变量 `CRM_HISTORY_HMAC_KEY`，缺失时 fail-closed（拒绝写入）。规则与联系人工单的汇合点：联系人工单合入后以其实现为准，替换 `app/masking.py`（README 对接点，测试 6/6 不变）。

## 桩与对接点（依赖 S2-IAM 与 企业变更历史工单）

| 桩 | 位置 | 替换点 |
|---|---|---|
| `record_change(session, object_type, object_id, action, before, after, actor, reason=None, operation_id=None)` | `app/change_log.py` | 签名与订单原文逐字一致；企业变更历史工单合入后整模块替换，调用方不变 |
| IAM 身份（`X-User-Id` 头 + 权限码 `crm.lead.read`/`crm.lead.write`） | `app/main.py::STUB_USER_PERMISSIONS` | S2-IAM 合入后替换 `require_permission` 依赖为真实鉴权 |
| `crm_change_log` 表结构 | `app/models.py` + `migrations/versions/0001_baseline.py` | 最小列集（签名所需字段）；真实工单合入后以迁移收编 |

## 统一技术约定落实

- 业务表含 `id(UUID)/org_id/site_id/created_at/created_by/updated_at/deleted_at`（软删除：`deleted_at` 非空即 404，不参与推导）
- 金额字段本单不涉及（`initial_score` 为整数分值）；配置只从环境变量读取；无第三方境外 SDK
- 404 口径：两个接口对不存在/已删除线索返回相同 body（防存在性泄漏）

## 验证记录

真实命令与原始输出见 `verification_log.md`（真实 PostgreSQL 16.9 @ 5433 运行；含变异试验：实现破坏后对应测试必须转红）。
