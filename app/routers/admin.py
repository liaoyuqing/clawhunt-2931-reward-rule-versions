"""Admin API: draft authoring, publishing, manual version switch."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from ..auth import require_admin
from ..clock import get_now
from ..config import get_settings
from ..db import get_session
from ..schemas import (
    PublishOut,
    RuleVersionCreate,
    RuleVersionListOut,
    RuleVersionOut,
    RuleVersionUpdate,
    SwitchRequest,
    SwitchResultOut,
)
from ..service import (
    activate_due_versions,
    create_version,
    delete_version,
    get_version,
    list_versions,
    publish_version,
    update_version,
)

router = APIRouter(prefix="/api/admin/ref/rule-versions", tags=["admin:reward-rule-versions"])


@router.get("", response_model=RuleVersionListOut)
def read_versions(
    org_id: UUID | None = Query(default=None),
    status_filter: str | None = Query(
        default=None,
        alias="status",
        pattern="^(draft|scheduled|active|retired)$",
    ),
    session: Session = Depends(get_session),
    _principal: str = Depends(require_admin),
) -> RuleVersionListOut:
    items = list_versions(session, org_id=org_id, status=status_filter)
    return RuleVersionListOut(
        items=[RuleVersionOut.model_validate(item) for item in items],
        total=len(items),
    )


@router.post("/switch", response_model=SwitchResultOut)
def switch_versions(
    payload: SwitchRequest | None = None,
    session: Session = Depends(get_session),
    now: datetime = Depends(get_now),
    _principal: str = Depends(require_admin),
) -> SwitchResultOut:
    """Same body as the cron task; exposed for operators and end-to-end tests."""
    switched_at = payload.now if payload and payload.now else now
    activated, retired = activate_due_versions(session, switched_at)
    return SwitchResultOut(
        switched_at=switched_at, activated=activated, retired=retired
    )


@router.post("", response_model=RuleVersionOut, status_code=status.HTTP_201_CREATED)
def create_rule_version(
    payload: RuleVersionCreate,
    session: Session = Depends(get_session),
    principal: str = Depends(require_admin),
) -> RuleVersionOut:
    version = create_version(session, payload, principal)
    return RuleVersionOut.model_validate(version)


@router.get("/{version_id}", response_model=RuleVersionOut)
def read_rule_version(
    version_id: UUID,
    session: Session = Depends(get_session),
    _principal: str = Depends(require_admin),
) -> RuleVersionOut:
    return RuleVersionOut.model_validate(get_version(session, version_id))


@router.put("/{version_id}", response_model=RuleVersionOut)
def update_rule_version(
    version_id: UUID,
    payload: RuleVersionUpdate,
    session: Session = Depends(get_session),
    _principal: str = Depends(require_admin),
) -> RuleVersionOut:
    return RuleVersionOut.model_validate(update_version(session, version_id, payload))


@router.delete("/{version_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule_version(
    version_id: UUID,
    session: Session = Depends(get_session),
    now: datetime = Depends(get_now),
    _principal: str = Depends(require_admin),
) -> Response:
    delete_version(session, version_id, now)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{version_id}/publish", response_model=PublishOut)
def publish_rule_version(
    version_id: UUID,
    session: Session = Depends(get_session),
    principal: str = Depends(require_admin),
    now: datetime = Depends(get_now),
) -> PublishOut:
    version, min_effective_from = publish_version(session, version_id, principal, now)
    return PublishOut(
        version=RuleVersionOut.model_validate(version),
        min_effective_from=min_effective_from,
        notice_period_days=get_settings().notice_period_days,
    )
