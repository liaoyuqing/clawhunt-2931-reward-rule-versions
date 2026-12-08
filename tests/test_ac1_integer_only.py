"""AC1: a float amount or rate anywhere in rule_json is rejected."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app.models import RewardRuleVersion
from tests.support import ADMIN_BASE, BASE_TIME, create_draft, sample_rule, set_path, version_body

FLOAT_CASES = [
    (("products", 0, "reward", "amount_fen"), 50000.0, "$.products[0].reward.amount_fen"),
    (("products", 0, "cap_fen"), 200000.0, "$.products[0].cap_fen"),
    (("products", 0, "min_paid_fen"), 100000.0, "$.products[0].min_paid_fen"),
    (("products", 1, "reward", "rate_bp"), 300.0, "$.products[1].reward.rate_bp"),
    (("annual_tiers", 1, "multiplier_bp"), 11000.0, "$.annual_tiers[1].multiplier_bp"),
    (("benefits", "points_per_fen"), 2.0, "$.benefits.points_per_fen"),
    (("protection_days",), 90.0, "$.protection_days"),
    (("clawback_days",), 90.0, "$.clawback_days"),
    (("min_payout_fen",), 10000.0, "$.min_payout_fen"),
]


@pytest.mark.parametrize("path, value, expected_path", FLOAT_CASES, ids=[case[2] for case in FLOAT_CASES])
def test_float_rejected_on_create(client, db_session, path, value, expected_path):
    body = version_body(BASE_TIME, rule=set_path(sample_rule(), path, value))
    response = client.post(ADMIN_BASE, json=body)

    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "RULE_JSON_INVALID"
    assert [error["path"] for error in detail["errors"]] == [expected_path]
    assert "float is not allowed" in detail["errors"][0]["message"]

    stored = db_session.execute(select(func.count()).select_from(RewardRuleVersion)).scalar_one()
    assert stored == 0


def test_float_rejected_on_update(client, db_session):
    draft = create_draft(client, version_body(BASE_TIME))
    body = {"rule_json": set_path(sample_rule(), ("products", 1, "reward", "rate_bp"), 3.0)}
    version_url = ADMIN_BASE + "/" + draft["id"]
    response = client.put(version_url, json=body)

    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "RULE_JSON_INVALID"
    assert response.json()["detail"]["errors"][0]["path"] == "$.products[1].reward.rate_bp"

    db_session.expire_all()
    stored = db_session.get(RewardRuleVersion, draft["id"])
    assert stored.rule_json == sample_rule()


def test_numeric_string_rejected(client):
    rule = set_path(sample_rule(), ("products", 0, "reward", "amount_fen"), "50000")
    response = client.post(ADMIN_BASE, json=version_body(BASE_TIME, rule=rule))

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "RULE_JSON_INVALID"
    assert detail["errors"][0]["path"] == "$.products[0].reward.amount_fen"
    assert "is not of type" in detail["errors"][0]["message"]


def test_integer_rule_is_accepted_and_stored_as_integers(client):
    draft = create_draft(client, version_body(BASE_TIME))
    assert draft["status"] == "draft"
    assert draft["rule_json"]["products"][0]["reward"]["amount_fen"] == 50000
    assert draft["rule_json"]["products"][1]["reward"]["rate_bp"] == 300
    for value in (
        draft["rule_json"]["products"][0]["cap_fen"],
        draft["rule_json"]["annual_tiers"][2]["multiplier_bp"],
        draft["rule_json"]["min_payout_fen"],
    ):
        assert isinstance(value, int) and not isinstance(value, bool)
