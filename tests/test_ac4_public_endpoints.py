"""AC4: anonymous callers get the current version and the full history."""

from __future__ import annotations

from datetime import timedelta

from tests.support import ADMIN_BASE, PUBLIC_BASE, create_draft, publish, version_body


def test_public_reads_work_without_any_credentials(client, clock):
    assert "authorization" not in {key.lower() for key in client.headers}
    assert "cookie" not in {key.lower() for key in client.headers}

    first = create_draft(client, version_body(clock.now + timedelta(days=7), version_code="RR-2027-01"))
    second = create_draft(client, version_body(clock.now + timedelta(days=37), version_code="RR-2027-02"))
    assert publish(client, first["id"]).status_code == 200
    assert publish(client, second["id"]).status_code == 200

    before_effective = client.get(PUBLIC_BASE + "/rules")
    assert before_effective.status_code == 200, before_effective.text
    assert before_effective.json()["active"] is None
    assert [item["version_code"] for item in before_effective.json()["scheduled"]] == [
        "RR-2027-01",
        "RR-2027-02",
    ]

    clock.now = clock.now + timedelta(days=8)
    effective = client.get(PUBLIC_BASE + "/rules")
    assert effective.status_code == 200
    assert effective.json()["active"]["version_code"] == "RR-2027-01"
    assert effective.json()["active"]["is_effective"] is True
    assert [item["version_code"] for item in effective.json()["scheduled"]] == ["RR-2027-02"]

    history = client.get(PUBLIC_BASE + "/rules/history")
    assert history.status_code == 200
    assert history.json()["total"] == 2


def test_switch_retires_previous_version_and_history_shows_it(client, clock):
    first = create_draft(client, version_body(clock.now + timedelta(days=7), version_code="RR-2027-01"))
    second = create_draft(client, version_body(clock.now + timedelta(days=14), version_code="RR-2027-02"))
    assert publish(client, first["id"]).status_code == 200
    assert publish(client, second["id"]).status_code == 200

    clock.now = clock.now + timedelta(days=8)
    first_switch = client.post(ADMIN_BASE + "/switch")
    assert first_switch.status_code == 200, first_switch.text
    assert first_switch.json()["activated"] == ["RR-2027-01"]
    assert first_switch.json()["retired"] == []

    clock.now = clock.now + timedelta(days=7)
    second_switch = client.post(ADMIN_BASE + "/switch")
    assert second_switch.status_code == 200, second_switch.text
    assert second_switch.json()["activated"] == ["RR-2027-02"]
    assert second_switch.json()["retired"] == ["RR-2027-01"]

    history = client.get(PUBLIC_BASE + "/rules/history")
    statuses = {item["version_code"]: item["status"] for item in history.json()["items"]}
    assert statuses == {"RR-2027-01": "retired", "RR-2027-02": "active"}

    for item in history.json()["items"]:
        assert "published_by" not in item
        assert "created_by" not in item


def test_public_endpoints_ignore_admin_token_mode(client, clock, monkeypatch):
    create_draft(client, version_body(clock.now + timedelta(days=7)))
    monkeypatch.setenv("ADMIN_AUTH_MODE", "token")
    monkeypatch.setenv("ADMIN_API_TOKEN", "qa-token-not-a-secret")

    assert client.get(ADMIN_BASE).status_code == 401
    assert client.get(PUBLIC_BASE + "/rules").status_code == 200
    assert client.get(PUBLIC_BASE + "/rules/history").status_code == 200


def test_public_endpoints_with_no_published_versions(client):
    rules = client.get(PUBLIC_BASE + "/rules")
    assert rules.status_code == 200
    assert rules.json()["active"] is None
    assert rules.json()["scheduled"] == []
    history = client.get(PUBLIC_BASE + "/rules/history")
    payload = history.json()
    assert payload["org_id"] == rules.json()["org_id"]
    assert payload["items"] == []
    assert payload["total"] == 0
