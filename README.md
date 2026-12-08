# 转介绍奖励规则版本化服务（工单 2931）

面向会员空间平台的后端服务：把「转介绍奖励规则」做成可版本化、可预告、可追溯的配置资产。
奖励规则以整数金额（分）和整数比例（基点）表达，发布前强制 7 天预告期，发布后不可原地修改，
新版本生效时旧版本自动退役，并提供无需登录的公开只读接口供前台展示当前生效与已预告规则。

## 范围

- `reward_rule_versions` 版本表：草稿 → 已发布（预告）→ 生效 → 退役，全程保留历史与操作人。
- 管理端：新增/查看/修改/删除草稿、发布、手动触发版本切换（也可由定时任务触发）。
- 公开端：当前生效规则、已预告规则、全部历史版本；不校验登录态。
- 规则体检：JSON Schema + 业务语义校验；金额/比例出现浮点直接拒绝。
- 已受理报备的版本锁定：提供 `lock_active_version()` 对接点，受理时固化规则版本 ID。

## 技术栈

| 组件 | 版本 |
| --- | --- |
| Python | 3.11 |
| FastAPI | 0.165.2 |
| SQLAlchemy | 2.1.10 |
| Alembic | 1.20.1 |
| PostgreSQL | 16（JSONB + 部分唯一索引） |
| psycopg | 3.3.9（binary） |
| jsonschema | 4.26.0（Draft 2020-12） |
| pytest | 8.4.2 |

目录：

```text
app/
  auth.py            # 管理端鉴权（当前为可切换的 mock 对接点）
  clock.py           # 可注入时钟，测试用固定时间
  config.py          # 环境变量配置
  db.py              # 懒加载引擎/会话
  errors.py          # 统一错误响应 {code,message,...}
  main.py            # 应用装配 /healthz /readyz
  models.py          # reward_rule_versions ORM
  rule_schema.py     # 浮点拦截 + JSON Schema + 语义校验 + 归一化
  schemas.py         # 请求/响应模型
  service.py         # 领域逻辑（创建/发布/切换/公开查询）
  routers/admin.py   # /api/admin/ref/rule-versions
  routers/public.py  # /api/public/ref/rules
  tasks/switch_versions.py  # 定时切换任务 CLI
schemas/reward_rule.schema.json
alembic/versions/0001_reward_rule_versions.py
tests/               # pytest，跑真实 PostgreSQL 16
samples/             # 虚构示例规则与摘要
scripts/             # 演示数据与公开接口自检脚本
```

## 快速开始

准备一个 PostgreSQL 16 数据库（需要 `jsonb`，无需扩展），然后：

```powershell
python -m venv .venv
. .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL = "postgresql+psycopg://app_user:CHANGE_ME@db-host:5432/reward_rules"
python -m alembic upgrade head
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

健康检查：`GET /healthz`、`GET /readyz`。

### 测试（真实库）

测试会自行执行 Alembic 迁移并逐用例清空 `reward_rule_versions`，因此必须使用独立测试库：

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://app_user:CHANGE_ME@db-host:5432/reward_rules_test"
python -m pytest -q
```

未设置 `TEST_DATABASE_URL` 时 pytest 以退出码 2 结束并提示格式，不会静默跳过数据库用例。

### 演示数据与公开接口自检

```powershell
$env:DATABASE_URL = "postgresql+psycopg://app_user:CHANGE_ME@db-host:5432/reward_rules"
python scripts/seed_demo.py        # 写入一个生效版本 + 一个已预告版本（全部虚构数据）
python scripts/demo_public_api.py  # 以匿名身份打印公开接口返回
```

## 环境变量

| 变量 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- |
| `DATABASE_URL` | 是 | 无 | SQLAlchemy URL，`postgresql+psycopg://user:pass@host:5432/db`；密码含特殊字符需 URL 编码 |
| `DEFAULT_ORG_ID` | 否 | `00000000-0000-0000-0000-000000000001` | 公开接口未显式传 `org_id` 时使用的机构 |
| `NOTICE_PERIOD_DAYS` | 否 | `7` | 发布到生效的最小预告天数 |
| `ADMIN_AUTH_MODE` | 否 | `stub` | `stub`：信任网关注入的身份；`token`：校验 `X-Admin-Token` |
| `ADMIN_API_TOKEN` | `token` 模式必填 | 空 | 共享令牌，仅用于联调，生产应替换为平台 SSO/RBAC |

配置从进程环境读取，不读取 `.env` 文件；仓库只提供 `.env.example` 说明字段。

## 数据模型

`reward_rule_versions` 关键列：

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid | 主键 |
| `org_id` / `site_id` | uuid / uuid? | 租户与站点 |
| `version_code` | varchar(64) | 机构内业务版本号，唯一（软删后可复用） |
| `title` | varchar(160) | 版本标题 |
| `rule_json` | jsonb | 规则正文，见 `docs/RULE_JSON.md` |
| `summary_md` | text | 面向运营/会员的说明，必须含计算示例 |
| `status` | varchar(16) | `draft` / `scheduled` / `active` / `retired` |
| `effective_from` | timestamptz | 生效时刻 |
| `published_at` / `published_by` | timestamptz? / varchar(120)? | 发布时刻与发布人 |
| `created_at` / `created_by` / `updated_at` / `deleted_at` | timestamptz / varchar / timestamptz / timestamptz? | 平台统一列，删除为软删 |

约束保证不变量：

- `(org_id, version_code) WHERE deleted_at IS NULL` 唯一；
- `(org_id) WHERE status = 'active' AND deleted_at IS NULL` 唯一 —— 任何时刻同一机构至多一个生效版本；
- `status` 只能是四个枚举值。

状态机：

```text
draft --publish(需预告期)--> scheduled --到点切换--> active --新版本生效--> retired
```

`scheduled` 表示已发布、等生效；`published_at` 非空是「已发布」的事实标记，发布后所有写操作返回 409。

## 接口

管理端（需鉴权，`stub` 模式无需请求头；`token` 模式带 `X-Admin-Token`）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/admin/ref/rule-versions` | 列表，可按 `org_id`、`status` 过滤 |
| POST | `/api/admin/ref/rule-versions` | 新建草稿，201 |
| GET | `/api/admin/ref/rule-versions/{id}` | 详情（含已退役版本） |
| PUT | `/api/admin/ref/rule-versions/{id}` | 修改草稿；已发布返回 409 |
| DELETE | `/api/admin/ref/rule-versions/{id}` | 软删草稿；已发布返回 409 |
| POST | `/api/admin/ref/rule-versions/{id}/publish` | 发布，进入预告期 |
| POST | `/api/admin/ref/rule-versions/switch` | 立即执行一次版本切换（补跑/演练） |

公开端（无登录态）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/public/ref/rules` | `active` 当前生效 + `scheduled` 已预告 |
| GET | `/api/public/ref/rules/history` | 全部已发布版本，倒序 |

示例：

```bash
curl -s -X POST "$BASE_URL/api/admin/ref/rule-versions" \
  -H "Content-Type: application/json" \
  -d @samples/create_v1.json

curl -s -X POST "$BASE_URL/api/admin/ref/rule-versions/$ID/publish"

curl -s "$BASE_URL/api/public/ref/rules"
```

发布成功返回：

```json
{
  "version": {"id": "...", "version_code": "RR-2027-01", "status": "scheduled", "published_at": "2027-01-04T00:00:00Z", "...": "..."},
  "min_effective_from": "2027-01-11T00:00:00Z",
  "notice_period_days": 7
}
```

## 错误码

错误响应统一为 `{"detail": {"code": "...", "message": "...", ...}}`：

| HTTP | code | 触发条件 |
| --- | --- | --- |
| 401 | `ADMIN_UNAUTHORIZED` | `token` 模式缺少 `X-Admin-Token` |
| 403 | `ADMIN_FORBIDDEN` | 令牌不匹配 |
| 404 | `VERSION_NOT_FOUND` | 版本不存在或已软删 |
| 409 | `VERSION_CODE_CONFLICT` | 同机构 `version_code` 已存在 |
| 409 | `VERSION_PUBLISHED_IMMUTABLE` | 修改/删除已发布版本 |
| 409 | `VERSION_ALREADY_PUBLISHED` | 重复发布 |
| 422 | `RULE_JSON_INVALID` | 规则校验失败，`errors` 给出 `path` 与 `message` |
| 422 | `NOTICE_PERIOD_TOO_SHORT` | 生效时间早于发布时刻 + 预告期，附 `min_effective_from` |
| 422 | `NO_UPDATABLE_FIELDS` | PUT 空对象 |
| 503 | `ADMIN_AUTH_NOT_CONFIGURED` | `token` 模式未配置令牌 |

## 版本切换

两种等价触发方式：

```powershell
# 定时任务，建议每分钟或每 5 分钟一次
python -m app.tasks.switch_versions
# 指定评估时刻与演练模式
python -m app.tasks.switch_versions --now 2027-01-12T00:00:00Z --dry-run
```

`POST /api/admin/ref/rule-versions/switch` 用于运维补跑；请求体可带 `{"now": "..."}` 便于回放。
任务只处理 `effective_from <= now` 的 `scheduled` 版本，按生效时间升序依次激活，
每次激活前把该机构原 `active` 版本置为 `retired`，依赖部分唯一索引兜底。

## 已受理报备的版本锁定

`app.service.lock_active_version(session, org_id, at)` 返回 `at` 时刻应生效的最近已发布版本。
报备受理时应把返回的版本 `id` 固化到报备单，结算与追回只读取该快照，不跟随后续规则变化；
公开历史接口保留退役版本，保证事后可核对。

## 验收对照

| AC | 内容 | 测试 |
| --- | --- | --- |
| AC1 | 浮点金额/比例被拒（422） | `tests/test_ac1_integer_only.py` |
| AC2 | 预告期不足 7 天拒绝发布（422） | `tests/test_ac2_notice_period.py` |
| AC3 | 已发布版本不可改（409） | `tests/test_ac3_published_immutable.py` |
| AC4 | 未登录可读当前与历史 | `tests/test_ac4_public_endpoints.py` |

补充用例在 `tests/test_versions_switch.py`（切换、唯一约束、CLI、语义校验）。详细证据见 `docs/ACCEPTANCE.md`。

## 设计取舍

- **整数而非 Decimal**：金额用分、比例用基点，数据库与 JSON 全链路 `integer`，从根上消除浮点误差；
  服务在 Schema 校验前先递归扫描 JSON 树，出现任何 `float` 立即 422，避免 `50000.0` 被静默接受。
- **发布即锁定**：`published_at` 一旦写入，PUT/DELETE/publish 全部 409；修正只能发新版本，历史可追溯。
- **预告期在服务端计算**：`min_effective_from = 发布时刻 + NOTICE_PERIOD_DAYS`，用服务端时钟，避免客户端伪造。
- **部分唯一索引兜底**：即使切换任务并发或被重复触发，数据库也保证同机构仅一个 `active`。
- **公开接口字段白名单**：只暴露规则正文与时间，`published_by`、`created_by` 等内部字段不外泄。

## 已知限制

- 鉴权当前是 mock 对接点（`stub`/共享令牌），生产需接入平台 SSO 与 RBAC，并在网关层限制管理端来源。
- 版本切换依赖外部调度器（K8s CronJob / Windows 计划任务 / 平台作业），服务内不内置调度循环；
  任务可安全重复执行，未到点版本不会被提前激活。
- 未实现规则变更审批流、通知推送与审计事件总线，仅保留 `published_by` 与时间戳。
- 单机构规模下单表足够；若规则量级或租户数显著增长，可再按 `org_id` 分区或引入读缓存。
- 示例规则、标题、计算说明均为虚构数据，不含任何真实客户信息。
