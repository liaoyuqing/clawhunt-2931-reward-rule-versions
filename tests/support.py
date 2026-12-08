"""Shared fictional fixtures for the acceptance tests."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

ORG_ID = UUID("11111111-1111-1111-1111-111111111111")
BASE_TIME = datetime(2027, 1, 4, 0, 0, 0, tzinfo=timezone.utc)
ADMIN_BASE = "/api/admin/ref/rule-versions"
PUBLIC_BASE = "/api/public/ref"


def sample_rule() -> dict[str, Any]:
    """Fictional but complete rule payload (all integers)."""
    return {
        "schema_version": 1,
        "products": [
            {
                "product_code": "SPACE-ANNUAL",
                "product_name": "年度会员空间权益包",
                "reward": {"mode": "fixed", "amount_fen": 50000},
                "cap_fen": 200000,
                "min_paid_fen": 100000,
            },
            {
                "product_code": "SPACE-EVENT",
                "product_name": "产业活动联合承办包",
                "reward": {"mode": "percentage", "rate_bp": 300},
                "cap_fen": 150000,
                "min_paid_fen": 50000,
            },
        ],
        "annual_tiers": [
            {"min_count": 0, "max_count": 4, "multiplier_bp": 10000},
            {"min_count": 5, "max_count": 9, "multiplier_bp": 11000},
            {"min_count": 10, "max_count": None, "multiplier_bp": 12500},
        ],
        "benefits": {"points_per_fen": 2},
        "protection_days": 90,
        "clawback_days": 90,
        "min_payout_fen": 10000,
    }


def sample_summary() -> str:
    """Public-facing summary that must carry a worked example."""
    return (
        "## 奖励计算示例（虚构数值）\n\n"
        "某转介绍人促成一个年度会员空间权益包，首笔实收 120000 分（1200 元）。\n"
        "固定奖励 50000 分，未超过单笔封顶 200000 分；当年已转化 6 单，"
        "落在 5–9 单档位，系数 11000（110%），应得 55000 分；"
        "达到结算起付线 10000 分后随月度结算支付。\n\n"
        "比例型产品的示例：首笔实收 80000 分（800 元），按 300 基点（3%）"
        "计 2400 分，封顶 150000 分不触发。\n\n"
        "保护期 90 天、追回期 90 天；会籍积分按每 1 分实收 2 分积分可选兑换。"
    )


def set_path(rule: dict[str, Any], path: tuple[Any, ...], value: Any) -> dict[str, Any]:
    """Return a deep copy of rule with path replaced."""
    cloned = deepcopy(rule)
    cursor: Any = cloned
    for key in path[:-1]:
        cursor = cursor[key]
    cursor[path[-1]] = value
    return cloned


def version_body(
    effective_from: datetime,
    *,
    version_code: str = "RR-2027-01",
    title: str = "2027 年度转介绍奖励规则（示例）",
    rule: dict[str, Any] | None = None,
    summary: str | None = None,
) -> dict[str, Any]:
    return {
        "version_code": version_code,
        "title": title,
        "rule_json": sample_rule() if rule is None else rule,
        "summary_md": sample_summary() if summary is None else summary,
        "effective_from": effective_from.isoformat(),
        "org_id": str(ORG_ID),
        "created_by": "qa:2931",
    }


def create_draft(client, body: dict[str, Any]):
    response = client.post(ADMIN_BASE, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def publish(client, version_id: str):
    return client.post(f"{ADMIN_BASE}/{version_id}/publish")
