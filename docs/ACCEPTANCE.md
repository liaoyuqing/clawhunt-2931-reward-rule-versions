# 验收证据与复现步骤

所有证据均在 PostgreSQL 16.16 真库上取得，未使用 SQLite 或 mock 数据库；HTTP 层使用 FastAPI TestClient/uvicorn 实际调用。

## 0. 环境与准备

```powershell
python -m venv .venv
. .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:TEST_DATABASE_URL = "postgresql+psycopg://app_user:CHANGE_ME@db-host:5432/reward_rules_test"
```

依赖版本（`pip show` 摘要）：fastapi 0.165.2、SQLAlchemy 2.1.10、alembic 1.20.1、psycopg 3.3.9、
jsonschema 4.26.0、pydantic 2.14.4、pytest 8.4.2。

## 1. 迁移可重放

```powershell
$env:DATABASE_URL = "postgresql+psycopg://app_user:CHANGE_ME@db-host:5432/reward_rules_fresh"
python -m alembic upgrade head
python -m alembic check
python -m alembic downgrade base
python -m alembic upgrade head
python -m alembic current
```

实测输出：`alembic check` 打印 `No new upgrade operations detected.`，`alembic current` 打印
`0001_reward_rule_versions (head)`；upgrade / downgrade / upgrade 三步均退出码 0。

## 2. 测试总览

```powershell
python -m pytest -v
```

实测：`collected 36 items`，`36 passed`，耗时约 45 秒（PG16 真库，每用例 TRUNCATE）。

## 3. 逐条 AC

### AC1 浮点金额/比例必须被拒（422）

- 用例：`tests/test_ac1_integer_only.py::test_float_rejected_on_create`（参数化 9 个字段）
  以及 `test_float_rejected_on_update`、`test_numeric_string_rejected`、`test_integer_rule_is_accepted_and_stored_as_integers`。
- 判据：POST/PUT 携带 `50000.0`、`3.0` 等浮点 → HTTP 422；`detail.code == "RULE_JSON_INVALID"`；
  `detail.errors[0].path` 精确指向字段（如 `$.products[0].reward.amount_fen`）；数据库中不产生任何行。
- 边界值：涉及 `amount_fen`、`cap_fen`、`min_paid_fen`、`rate_bp`、`multiplier_bp`、`points_per_fen`、
  `protection_days`、`clawback_days`、`min_payout_fen` 九个数值字段；整数 `50000` 正常 201 且落库为 `int`。
- 失败长相：若拦截失效，服务会返回 201 并在 JSONB 里留下 `50000.0`；测试断言 422 会直接失败。
- 实测：12 个用例通过。浮点错误消息为
  `float is not allowed; send an integer instead (money in fen, rates in basis points)`。

### AC2 预告期不足 7 天不得发布（422）

- 用例：`tests/test_ac2_notice_period.py`。
- 判据：`effective_from = 发布时刻 + 7 天` 整 → 200，状态 `scheduled`，`published_at` 写入，
  `min_effective_from = now + 7d`；`effective_from = now + 7 天 - 1 秒` → 422，`code = NOTICE_PERIOD_TOO_SHORT`，
  且数据库仍为 `draft`、`published_at` 为空；改成 `+8 天` 后重新发布 → 200。
- 边界值：恰好 7 天（通过）与 7 天减 1 秒（拒绝）；另测 `+6 天` 拒绝。
- 失败长相：若边界写反，`+7d-1s` 会返回 200 并提前生效，测试在状态断言处失败。
- 实测：3 个用例通过。

### AC3 已发布版本不可修改（409）

- 用例：`tests/test_ac3_published_immutable.py`。
- 判据：分别 PUT `title`、`summary_md`、`rule_json` → 均 409，`code = VERSION_PUBLISHED_IMMUTABLE`，
  响应带 `version_code` 与 `published_at`；DELETE → 409；重复 publish → 409 `VERSION_ALREADY_PUBLISHED`；
  三次写尝试后重新 GET，内容与发布时逐字段一致；随后创建并发布 `RR-2027-02` 成功。
- 边界值：发布后的任意一次写操作（含仅改标题）；草稿仍可改。
- 失败长相：若允许原地改，PUT 返回 200，测试断言 409 失败，且历史版本内容漂移。
- 实测：7 个用例通过。

### AC4 未登录可读当前与历史

- 用例：`tests/test_ac4_public_endpoints.py`。
- 判据：请求不带 `Authorization` / `Cookie`；发布 v1（+7 天）与 v2（+37 天）后 `GET /api/public/ref/rules`
  返回 `active = null`、`scheduled = [v1, v2]`；时钟推进到 +8 天后切换，`active = v1`；
  再推进到 +15 天并切换，`active = v2`、v1 变 `retired`；`GET /rules/history` 返回两版且不含
  `published_by` / `created_by`；把管理端切成令牌模式后，管理端 401 而公开端仍 200；
  无已发布版本时 `active = null`、`scheduled = []`、`history.total = 0`。
- 边界值：公开接口在管理端鉴权开启（401）时仍可访问；草稿绝不出现在历史里。
- 失败长相：若公开接口误挂鉴权依赖，未带凭证的请求返回 401，测试断言 200 失败。
- 实测：4 个用例通过。

## 4. 补充用例（`tests/test_versions_switch.py`）

- 一次切换两个同时到期版本：`activated = [RR-01, RR-02]`、`retired = [RR-01]`，最终只有 `RR-02` 为 `active`；
- 部分唯一索引 `uq_reward_rule_versions_active_org` 在绕过服务层直接置两条 `active` 时抛 `IntegrityError`；
- `lock_active_version()` 锁定受理时刻应生效的版本，退役后仍可按 id 取回快照；
- CLI 子进程 `python -m app.tasks.switch_versions --now 2027-01-12T00:00:00Z` 与 `--dry-run` 均可跑通，
  `--dry-run` 不改变任何状态；
- 同机构重复 `version_code` → 409；阶梯缺口 → 422 且 `path = $.annual_tiers[1].min_count`；
- 阶梯乱序提交时，错误 `path` 仍指向调用方原始下标（`$.annual_tiers[2].min_count`，期望 10）；
  开放式档位不在最后 → 422；公开历史不含 `draft`。

实测：10 个用例通过。

## 5. 真实 HTTP 冒烟

```powershell
$env:DATABASE_URL = "postgresql+psycopg://app_user:CHANGE_ME@db-host:5432/reward_rules"
python scripts/seed_demo.py
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

实测（真实 uvicorn 进程 + `httpx` 客户端，未带任何凭证）：

```text
GET /healthz                 -> 200 {"status":"ok","version":"1.0.0"}
GET /readyz                  -> 200 {"status":"ready"}
GET /api/public/ref/rules    -> 200 active=RR-2027-01 scheduled=[RR-2027-02] notice_period_days=7
GET /api/public/ref/rules/history -> 200 total=2
```

时间字段统一输出为 UTC、以 `Z` 结尾（`2026-12-18T04:52:08Z`），不随数据库会话时区漂移。

## 6. 失败样例（真实响应）

浮点金额：

```json
{"detail":{"code":"RULE_JSON_INVALID",
 "message":"rule_json failed validation; money must be integer fen and rates integer basis points",
 "errors":[{"path":"$.products[0].reward.amount_fen",
   "message":"float is not allowed; send an integer instead (money in fen, rates in basis points)"}]}}
```

预告期不足：

```json
{"detail":{"code":"NOTICE_PERIOD_TOO_SHORT",
 "message":"effective_from must be at least the notice period after the publish instant",
 "effective_from":"2027-01-10T23:59:59Z",
 "min_effective_from":"2027-01-11T00:00:00Z",
 "notice_period_days":7}}
```

修改已发布版本：

```json
{"detail":{"code":"VERSION_PUBLISHED_IMMUTABLE",
 "message":"published rule versions are immutable; create a new version instead",
 "version_code":"RR-2027-01","status":"scheduled",
 "published_at":"2027-01-04T00:00:00Z"}}
```
