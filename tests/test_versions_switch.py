"""Version switching task, uniqueness invariants, and intake version locking."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import RewardRuleVersion
from app.service import lock_active_version
from tests.support import ADMIN_BASE, BASE_TIME, ORG_ID, create_draft, publish, sample_rule, version_body

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def make_row(code: str, status: str, effective_from, *, published: bool = True):
    return RewardRuleVersion(
        org_id=ORG_ID,
        version_code=code,
        title="示例版本 " + code,
        rule_json=sample_rule(),
        summary_md="示例说明",
        status=status,
        effective_from=effective_from,
        published_at=BASE_TIME if published else None,
        published_by="qa:2931" if published else None,
        created_by="qa:2931",
    )


def test_switch_activates_both_due_versions_and_keeps_one_active(client, clock, db_session):
    first = create_draft(client, version_body(clock.now + timedelta(days=7), version_code="RR-01"))
    second = create_draft(client, version_body(clock.now + timedelta(days=8), version_code="RR-02"))
    assert publish(client, first["id"]).status_code == 200
    assert publish(client, second["id"]).status_code == 200

    clock.now = clock.now + timedelta(days=9)
    switched = client.post(ADMIN_BASE + "/switch")

    assert switched.status_code == 200, switched.text
    assert switched.json()["activated"] == ["RR-01", "RR-02"]
    assert switched.json()["retired"] == ["RR-01"]

    db_session.expire_all()
    rows = {
        row.version_code: row.status
        for row in db_session.execute(select(RewardRuleVersion)).scalars().all()
    }
    assert rows == {"RR-01": "retired", "RR-02": "active"}

    again = client.post(ADMIN_BASE + "/switch")
    assert again.json()["activated"] == []
    assert again.json()["retired"] == []


def test_partial_unique_index_blocks_two_active_versions(db_session):
    db_session.add(make_row("RR-A", "active", BASE_TIME))
    db_session.commit()

    db_session.add(make_row("RR-B", "active", BASE_TIME + timedelta(days=1)))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    active = db_session.execute(
        select(RewardRuleVersion).where(RewardRuleVersion.status == "active")
    ).scalars().all()
    assert [row.version_code for row in active] == ["RR-A"]


def test_intake_locks_the_version_effective_at_acceptance(db_session):
    old = make_row("RR-OLD", "retired", BASE_TIME - timedelta(days=200))
    current = make_row("RR-CUR", "active", BASE_TIME - timedelta(days=30))
    db_session.add_all([old, current])
    db_session.commit()

    locked = lock_active_version(db_session, ORG_ID, BASE_TIME)
    assert locked is not None and locked.version_code == "RR-CUR"

    snapshot_id = locked.id
    later = lock_active_version(db_session, ORG_ID, BASE_TIME + timedelta(days=400))
    assert later.version_code == "RR-CUR"

    snapshot = db_session.get(RewardRuleVersion, snapshot_id)
    assert snapshot is not None
    assert snapshot.version_code == "RR-CUR"
    assert snapshot.rule_json == sample_rule()


def test_cli_switch_task_runs_against_postgres(client, clock, db_session):
    draft = create_draft(client, version_body(clock.now + timedelta(days=7)))
    assert publish(client, draft["id"]).status_code == 200

    env = os.environ.copy()
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.tasks.switch_versions",
            "--now",
            "2027-01-12T00:00:00Z",
        ],
        cwd=str(PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["activated"] == ["RR-2027-01"]
    assert payload["retired"] == []
    assert payload["dry_run"] is False

    db_session.expire_all()
    stored = db_session.execute(
        select(RewardRuleVersion).where(RewardRuleVersion.id == draft["id"])
    ).scalar_one()
    assert stored.status == "active"


def test_cli_dry_run_does_not_change_status(client, clock, db_session):
    draft = create_draft(client, version_body(clock.now + timedelta(days=7)))
    assert publish(client, draft["id"]).status_code == 200

    env = os.environ.copy()
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.tasks.switch_versions",
            "--now",
            "2027-01-12T00:00:00Z",
            "--dry-run",
        ],
        cwd=str(PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["activated"] == ["RR-2027-01"]
    assert payload["dry_run"] is True

    db_session.expire_all()
    stored = db_session.execute(
        select(RewardRuleVersion).where(RewardRuleVersion.id == draft["id"])
    ).scalar_one()
    assert stored.status == "scheduled"


def test_duplicate_version_code_returns_409(client, clock):
    create_draft(client, version_body(clock.now + timedelta(days=7)))
    response = client.post(ADMIN_BASE, json=version_body(clock.now + timedelta(days=9)))

    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "VERSION_CODE_CONFLICT"


def test_tier_gap_is_rejected_with_path(client, clock):
    rule = sample_rule()
    rule["annual_tiers"] = [
        {"min_count": 0, "max_count": 3, "multiplier_bp": 10000},
        {"min_count": 5, "max_count": None, "multiplier_bp": 11000},
    ]
    response = client.post(ADMIN_BASE, json=version_body(clock.now, rule=rule))

    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "RULE_JSON_INVALID"
    assert detail["errors"][0]["path"] == "$.annual_tiers[1].min_count"
    assert "contiguous" in detail["errors"][0]["message"]


def test_open_ended_tier_must_be_last(client, clock):
    rule = sample_rule()
    rule["annual_tiers"] = [
        {"min_count": 0, "max_count": None, "multiplier_bp": 10000},
        {"min_count": 5, "max_count": 9, "multiplier_bp": 11000},
    ]
    response = client.post(ADMIN_BASE, json=version_body(clock.now, rule=rule))

    assert response.status_code == 422, response.text
    assert "only the last tier may be open-ended" in response.json()["detail"]["errors"][0]["message"]


def test_tier_gap_path_reflects_payload_order(client, clock):
    rule = sample_rule()
    rule["annual_tiers"] = [
        {"min_count": 5, "max_count": 9, "multiplier_bp": 11000},
        {"min_count": 0, "max_count": 4, "multiplier_bp": 10000},
        {"min_count": 12, "max_count": None, "multiplier_bp": 12500},
    ]
    response = client.post(ADMIN_BASE, json=version_body(clock.now, rule=rule))

    assert response.status_code == 422, response.text
    errors = response.json()["detail"]["errors"]
    assert errors[0]["path"] == "$.annual_tiers[2].min_count"
    assert "expected min_count = 10" in errors[0]["message"]


def test_public_history_excludes_drafts(client, clock):
    create_draft(client, version_body(clock.now + timedelta(days=7)))
    history = client.get("/api/public/ref/rules/history")
    assert history.status_code == 200
    assert history.json()["total"] == 0
