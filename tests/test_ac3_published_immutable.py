"""AC3: any mutation of a published version is rejected with 409."""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.support import ADMIN_BASE, BASE_TIME, create_draft, publish, sample_rule, set_path, version_body


def published_version(client, clock, code: str = "RR-2027-01"):
    draft = create_draft(
        client,
        version_body(clock.now + timedelta(days=7), version_code=code),
    )
    response = publish(client, draft["id"])
    assert response.status_code == 200, response.text
    return draft


@pytest.mark.parametrize(
    "payload",
    [
        {"title": "试图修改已发布版本的标题"},
        {"summary_md": "试图改写面向报备方的说明"},
        {"rule_json": set_path(sample_rule(), ("products", 0, "cap_fen"), 999999)},
    ],
    ids=["title", "summary", "rule_json"],
)
def test_update_published_returns_409(client, clock, payload):
    draft = published_version(client, clock)
    version_url = ADMIN_BASE + "/" + draft["id"]
    response = client.put(version_url, json=payload)

    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "VERSION_PUBLISHED_IMMUTABLE"
    assert detail["version_code"] == "RR-2027-01"


def test_delete_published_returns_409(client, clock):
    draft = published_version(client, clock)
    version_url = ADMIN_BASE + "/" + draft["id"]
    response = client.delete(version_url)

    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "VERSION_PUBLISHED_IMMUTABLE"


def test_republish_returns_409(client, clock):
    draft = published_version(client, clock)
    second = publish(client, draft["id"])

    assert second.status_code == 409, second.text
    assert second.json()["detail"]["code"] == "VERSION_ALREADY_PUBLISHED"


def test_published_content_stays_unchanged(client, clock):
    draft = published_version(client, clock)
    version_url = ADMIN_BASE + "/" + draft["id"]
    client.put(version_url, json={"title": "被拒绝的标题"})
    fetched = client.get(version_url)

    assert fetched.status_code == 200
    assert fetched.json()["title"] == draft["title"]
    assert fetched.json()["rule_json"] == sample_rule()
    assert fetched.json()["status"] == "scheduled"


def test_successor_version_is_the_supported_path(client, clock):
    original = published_version(client, clock)
    successor = create_draft(
        client,
        version_body(
            clock.now + timedelta(days=30),
            version_code="RR-2027-02",
            title="2027 年度转介绍奖励规则（修订版）",
        ),
    )
    assert successor["id"] != original["id"]
    assert successor["status"] == "draft"
    assert publish(client, successor["id"]).status_code == 200
