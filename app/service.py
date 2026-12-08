"""Domain service: create / edit / publish / switch / public reads."""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .clock import as_utc
from .config import get_settings
from .errors import api_error
from .models import RewardRuleVersion
from .rule_schema import RuleJsonError, validate_rule_json
from .schemas import RuleVersionCreate, RuleVersionUpdate


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return as_utc(value).isoformat().replace("+00:00", "Z")


def _rule_json_http_error(exc: RuleJsonError):
    return api_error(
        422,
        "RULE_JSON_INVALID",
        "rule_json failed validation; money must be integer fen and rates integer basis points",
        errors=exc.errors,
    )


def _notice_min_effective(now: datetime) -> timedelta:
    return timedelta(days=get_settings().notice_period_days)


def get_version(session: Session, version_id: UUID, *, for_update: bool = False) -> RewardRuleVersion:
    stmt = select(RewardRuleVersion).where(
        RewardRuleVersion.id == version_id,
        RewardRuleVersion.deleted_at.is_(None),
    )
    if for_update:
        stmt = stmt.with_for_update()
    version = session.execute(stmt).scalar_one_or_none()
    if version is None:
        raise api_error(404, "VERSION_NOT_FOUND", f"reward rule version {version_id} not found")
    return version


def create_version(
    session: Session,
    payload: RuleVersionCreate,
    principal: str,
) -> RewardRuleVersion:
    try:
        normalized_rule = validate_rule_json(payload.rule_json)
    except RuleJsonError as exc:
        raise _rule_json_http_error(exc) from exc

    org_id = payload.resolved_org_id()
    duplicate = session.execute(
        select(RewardRuleVersion.id).where(
            RewardRuleVersion.org_id == org_id,
            RewardRuleVersion.version_code == payload.version_code,
            RewardRuleVersion.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if duplicate is not None:
        raise api_error(
            409,
            "VERSION_CODE_CONFLICT",
            f"version_code '{payload.version_code}' already exists for this organisation",
        )

    version = RewardRuleVersion(
        org_id=org_id,
        site_id=payload.site_id,
        version_code=payload.version_code,
        title=payload.title,
        rule_json=normalized_rule,
        summary_md=payload.summary_md,
        status="draft",
        effective_from=payload.effective_from,
        published_at=None,
        published_by=None,
        created_by=payload.created_by or principal,
    )
    session.add(version)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise api_error(
            409,
            "VERSION_CODE_CONFLICT",
            f"version_code '{payload.version_code}' already exists for this organisation",
        ) from exc
    session.refresh(version)
    return version


def update_version(
    session: Session,
    version_id: UUID,
    payload: RuleVersionUpdate,
) -> RewardRuleVersion:
    version = get_version(session, version_id, for_update=True)
    if version.status != "draft" or version.published_at is not None:
        raise api_error(
            409,
            "VERSION_PUBLISHED_IMMUTABLE",
            "published rule versions are immutable; create a new version instead",
            version_code=version.version_code,
            status=version.status,
            published_at=_iso(version.published_at),
        )
    if not payload.has_changes():
        raise api_error(422, "NO_UPDATABLE_FIELDS", "request body carries no updatable field")

    if payload.title is not None:
        version.title = payload.title
    if payload.summary_md is not None:
        version.summary_md = payload.summary_md
    if payload.effective_from is not None:
        version.effective_from = payload.effective_from
    if payload.site_id is not None:
        version.site_id = payload.site_id
    if payload.rule_json is not None:
        try:
            version.rule_json = validate_rule_json(payload.rule_json)
        except RuleJsonError as exc:
            raise _rule_json_http_error(exc) from exc

    session.commit()
    session.refresh(version)
    return version


def delete_version(session: Session, version_id: UUID, now: datetime) -> None:
    version = get_version(session, version_id, for_update=True)
    if version.status != "draft" or version.published_at is not None:
        raise api_error(
            409,
            "VERSION_PUBLISHED_IMMUTABLE",
            "published rule versions cannot be deleted; retire them by publishing a successor",
            version_code=version.version_code,
            status=version.status,
        )
    version.deleted_at = now
    session.commit()


def publish_version(
    session: Session,
    version_id: UUID,
    principal: str,
    now: datetime,
) -> tuple[RewardRuleVersion, datetime]:
    now = as_utc(now)
    version = get_version(session, version_id, for_update=True)
    if version.status != "draft" or version.published_at is not None:
        raise api_error(
            409,
            "VERSION_ALREADY_PUBLISHED",
            "this version has already been published; publish a new version instead",
            version_code=version.version_code,
            status=version.status,
            published_at=_iso(version.published_at),
        )

    try:
        version.rule_json = validate_rule_json(version.rule_json)
    except RuleJsonError as exc:
        raise _rule_json_http_error(exc) from exc

    notice = _notice_min_effective(now)
    min_effective_from = now + notice
    effective_from = as_utc(version.effective_from)
    if effective_from < min_effective_from:
        raise api_error(
            422,
            "NOTICE_PERIOD_TOO_SHORT",
            "effective_from must be at least the notice period after the publish instant",
            effective_from=_iso(effective_from),
            min_effective_from=_iso(min_effective_from),
            notice_period_days=get_settings().notice_period_days,
        )

    version.published_at = now
    version.published_by = principal
    version.status = "scheduled"
    session.commit()
    session.refresh(version)
    return version, min_effective_from


def activate_due_versions(
    session: Session, now: datetime, *, commit: bool = True
) -> tuple[list[str], list[str]]:
    """Version-switch task body: scheduled + due -> active, previous active -> retired."""
    now = as_utc(now)
    due = (
        session.execute(
            select(RewardRuleVersion)
            .where(
                RewardRuleVersion.status == "scheduled",
                RewardRuleVersion.deleted_at.is_(None),
                RewardRuleVersion.effective_from <= now,
            )
            .order_by(RewardRuleVersion.effective_from, RewardRuleVersion.created_at)
            .with_for_update()
        )
        .scalars()
        .all()
    )
    activated: list[str] = []
    retired: list[str] = []
    for version in due:
        active_rows = (
            session.execute(
                select(RewardRuleVersion)
                .where(
                    RewardRuleVersion.org_id == version.org_id,
                    RewardRuleVersion.status == "active",
                    RewardRuleVersion.deleted_at.is_(None),
                    RewardRuleVersion.id != version.id,
                )
                .with_for_update()
            )
            .scalars()
            .all()
        )
        for previous in active_rows:
            previous.status = "retired"
            retired.append(previous.version_code)
        session.flush()
        version.status = "active"
        activated.append(version.version_code)
        session.flush()
    if due and commit:
        session.commit()
    return activated, retired


def lock_active_version(
    session: Session, org_id: UUID, at: datetime
) -> RewardRuleVersion | None:
    """Intake integration point: capture this id at acceptance and keep it forever."""
    at = as_utc(at)
    return session.execute(
        select(RewardRuleVersion)
        .where(
            RewardRuleVersion.org_id == org_id,
            RewardRuleVersion.deleted_at.is_(None),
            RewardRuleVersion.published_at.is_not(None),
            RewardRuleVersion.status.in_(("active", "scheduled")),
            RewardRuleVersion.effective_from <= at,
        )
        .order_by(RewardRuleVersion.effective_from.desc())
        .limit(1)
    ).scalar_one_or_none()


def list_versions(
    session: Session,
    org_id: UUID | None = None,
    status: str | None = None,
) -> list[RewardRuleVersion]:
    stmt = select(RewardRuleVersion).where(RewardRuleVersion.deleted_at.is_(None))
    if org_id is not None:
        stmt = stmt.where(RewardRuleVersion.org_id == org_id)
    if status is not None:
        stmt = stmt.where(RewardRuleVersion.status == status)
    stmt = stmt.order_by(
        RewardRuleVersion.effective_from.desc(),
        RewardRuleVersion.created_at.desc(),
    )
    return list(session.execute(stmt).scalars().all())


def public_rules(
    session: Session, org_id: UUID, now: datetime
) -> tuple[RewardRuleVersion | None, list[RewardRuleVersion]]:
    """Current effective version (by effective_from, not by task timing) + announced."""
    now = as_utc(now)
    rows = [
        row
        for row in list_versions(session, org_id=org_id)
        if row.published_at is not None
    ]
    rows.sort(key=lambda row: row.effective_from, reverse=True)
    active = next(
        (
            row
            for row in rows
            if as_utc(row.effective_from) <= now and row.status in ("active", "scheduled")
        ),
        None,
    )
    scheduled = sorted(
        (
            row
            for row in rows
            if as_utc(row.effective_from) > now and row.status in ("active", "scheduled")
        ),
        key=lambda row: row.effective_from,
    )
    return active, scheduled


def public_history(
    session: Session, org_id: UUID, now: datetime
) -> list[RewardRuleVersion]:
    now = as_utc(now)
    rows = [
        row
        for row in list_versions(session, org_id=org_id)
        if row.published_at is not None
    ]
    rows.sort(key=lambda row: row.effective_from, reverse=True)
    return rows

