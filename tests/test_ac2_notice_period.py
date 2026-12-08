"""AC2: publishing requires effective_from >= publish instant + 7 days."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select

from app.models import RewardRuleVersion
from tests.support import ADMIN_BASE, BASE_TIME, create_draft, publish, version_body


def parse_iso(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def test_exactly_seven_days_ahead_is_allowed(client, clock):
    draft = create_draft(client, version_body(clock.now + timedelta(days=7)))
    response = publish(client, draft["id"])

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["version"]["status"] == "scheduled"
    assert parse_iso(payload["version"]["effective_from"]) == clock.now + timedelta(days=7)
    assert parse_iso(payload["version"]["published_at"]) == clock.now
    assert parse_iso(payload["min_effective_from"]) == clock.now + timedelta(days=7)
    assert payload["notice_period_days"] == 7


def test_seven_days_minus_one_second_returns_422(client, clock, db_session):
    effective_from = clock.now + timedelta(days=7) - timedelta(seconds=1)
    draft = create_draft(client, version_body(effective_from))
    response = publish(client, draft["id"])

    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "NOTICE_PERIOD_TOO_SHORT"
    assert parse_iso(detail["effective_from"]) == effective_from
    assert parse_iso(detail["min_effective_from"]) == clock.now + timedelta(days=7)
    assert detail["notice_period_days"] == 7

    db_session.expire_all()
    stored = db_session.execute(
        select(RewardRuleVersion).where(RewardRuleVersion.id == draft["id"])
    ).scalar_one()
    assert stored.status == "draft"
    assert stored.published_at is None


def test_six_days_ahead_returns_422_and_can_be_fixed(client, clock):
    draft = create_draft(client, version_body(clock.now + timedelta(days=6)))
    rejected = publish(client, draft["id"])

    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "NOTICE_PERIOD_TOO_SHORT"

    version_url = ADMIN_BASE + "/" + draft["id"]
    patched = client.put(
        version_url,
        json={"effective_from": (clock.now + timedelta(days=8)).isoformat()},
    )
    assert patched.status_code == 200, patched.text

    accepted = publish(client, draft["id"])
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["version"]["status"] == "scheduled"
