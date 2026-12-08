"""Public, unauthenticated rule endpoints (no auth dependency on purpose)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..clock import as_utc, get_now
from ..config import get_settings
from ..db import get_session
from ..models import RewardRuleVersion
from ..schemas import (
    PublicHistoryOut,
    PublicRuleVersionOut,
    PublicRulesOut,
)
from ..service import public_history, public_rules

router = APIRouter(prefix="/api/public/ref", tags=["public:reward-rules"])


def _project(version: RewardRuleVersion, now: datetime) -> PublicRuleVersionOut:
    return PublicRuleVersionOut(
        id=version.id,
        version_code=version.version_code,
        title=version.title,
        rule_json=version.rule_json,
        summary_md=version.summary_md,
        status=version.status,
        effective_from=version.effective_from,
        published_at=version.published_at,
        is_effective=(
            as_utc(version.effective_from) <= as_utc(now)
            and version.status in ("active", "scheduled")
        ),
    )


def _org(org_id: UUID | None) -> UUID:
    return org_id or get_settings().default_org_id


@router.get("/rules", response_model=PublicRulesOut)
def read_public_rules(
    org_id: UUID | None = Query(default=None),
    session: Session = Depends(get_session),
    now: datetime = Depends(get_now),
) -> PublicRulesOut:
    target_org = _org(org_id)
    active, scheduled = public_rules(session, target_org, now)
    return PublicRulesOut(
        org_id=target_org,
        server_time=now,
        notice_period_days=get_settings().notice_period_days,
        active=None if active is None else _project(active, now),
        scheduled=[_project(item, now) for item in scheduled],
    )


@router.get("/rules/history", response_model=PublicHistoryOut)
def read_public_history(
    org_id: UUID | None = Query(default=None),
    session: Session = Depends(get_session),
    now: datetime = Depends(get_now),
) -> PublicHistoryOut:
    target_org = _org(org_id)
    items = public_history(session, target_org, now)
    return PublicHistoryOut(
        org_id=target_org,
        server_time=now,
        items=[_project(item, now) for item in items],
        total=len(items),
    )
