# 规则正文（rule_json）规约

`rule_json` 以 JSONB 存储，写入前经过三层校验：

1. **浮点拦截**：递归扫描整棵 JSON 树，任何 `float`（含 `50000.0`、`3.0`）直接 422；
2. **JSON Schema**（`schemas/reward_rule.schema.json`，Draft 2020-12，`additionalProperties: false`）；
3. **业务语义**：年度阶梯必须从 0 起、连续、开区间只能出现在最后一档；产品编码不可重复。

通过后归一化：缺省 `protection_days` / `clawback_days` 补 90，阶梯按 `min_count` 升序落库。

## 顶层字段

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `schema_version` | integer | 是 | 固定 `1` |
| `products` | array | 是 | 至少一项，见下 |
| `annual_tiers` | array | 是 | 至少一项，见下 |
| `benefits` | object | 否 | `points_per_fen`：每 1 分实收赠送的会籍积分，1–100 |
| `protection_days` | integer | 否 | 默认 90，0–3650 |
| `clawback_days` | integer | 否 | 默认 90，0–3650 |
| `min_payout_fen` | integer | 是 | 结算起付线，单位分 |

## 产品奖励（products[]）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `product_code` | string | 是 | 机构内唯一，字母数字开头，可含 `_ . -`，≤64 |
| `product_name` | string | 是 | 展示名，≤120 |
| `reward.mode` | string | 是 | `fixed` 或 `percentage` |
| `reward.amount_fen` | integer | `fixed` 必填 | 固定奖励金额（分） |
| `reward.rate_bp` | integer | `percentage` 必填 | 比例基点，`10000` = 100% |
| `cap_fen` | integer | 是 | 单笔封顶（分） |
| `min_paid_fen` | integer | 是 | 该产品计入奖励的最低实收（分） |

比例奖励按「实收 × rate_bp / 10000」向下取整到分，再与 `cap_fen` 取小。

## 年度阶梯（annual_tiers[]）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `min_count` | integer | 是 | 该档起始单数（含） |
| `max_count` | integer / null | 是 | 该档结束单数（含）；最后一档必须为 `null` |
| `multiplier_bp` | integer | 是 | 系数基点，`10000` = 1.0 倍，下限 1 |

语义要求：按 `min_count` 升序后，第一档必须从 0 开始；相邻档 `下一档.min_count = 上一档.max_count + 1`；
只有最后一档允许 `max_count = null`。违反时返回 422，`path` 指向具体档位。

## 合法示例

```json
{
  "schema_version": 1,
  "products": [
    {"product_code": "SPACE-ANNUAL", "product_name": "年度会员空间权益包",
     "reward": {"mode": "fixed", "amount_fen": 50000},
     "cap_fen": 200000, "min_paid_fen": 100000},
    {"product_code": "SPACE-EVENT", "product_name": "产业活动联合承办包",
     "reward": {"mode": "percentage", "rate_bp": 300},
     "cap_fen": 150000, "min_paid_fen": 50000}
  ],
  "annual_tiers": [
    {"min_count": 0, "max_count": 4, "multiplier_bp": 10000},
    {"min_count": 5, "max_count": 9, "multiplier_bp": 11000},
    {"min_count": 10, "max_count": null, "multiplier_bp": 12500}
  ],
  "benefits": {"points_per_fen": 2},
  "protection_days": 90,
  "clawback_days": 90,
  "min_payout_fen": 10000
}
```

## 校验失败示例

浮点金额：

```json
{"detail": {"code": "RULE_JSON_INVALID", "message": "rule_json failed validation", "errors": [
  {"path": "$.products[0].reward.amount_fen",
   "message": "float is not allowed; send an integer instead (money in fen, rates in basis points)"}]}}
```

阶梯缺口（0–4 后直接 6–9）：

```json
{"detail": {"code": "RULE_JSON_INVALID", "errors": [
  {"path": "$.annual_tiers[1].min_count",
   "message": "annual_tiers must be contiguous starting at 0; expected min_count 5"}]}}
```

`errors` 为数组：一次请求可返回多处问题，`path` 使用 `$.field[0].sub` 形式。
