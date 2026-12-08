"""Request/response models for the admin and public rule-version APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator

from .config import get_settings
from .clock import as_utc

VersionStatus = Literal["draft", "scheduled", "active", "retired"]


class UtcModel(BaseModel):
    """Serialise every timestamp as UTC with a trailing Z, whatever the DB session timezone."""

    @field_serializer(
        "effective_from",
        "published_at",
        "created_at",
        "updated_at",
        "server_time",
        "switched_at",
        "min_effective_from",
        check_fields=False,
        when_used="json",
    )
    @classmethod
    def _serialize_utc(cls, value: datetime | None) -> str | None:
        if value is None:
            return None
        return as_utc(value).isoformat().replace("+00:00", "Z")


class RuleVersionCreate(BaseModel):
    version_code: str = Field(
        min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"
    )
    title: str = Field(min_length=1, max_length=160)
    rule_json: dict[str, Any]
    summary_md: str = Field(min_length=1, max_length=20000)
    effective_from: datetime
    org_id: UUID | None = None
    site_id: UUID | None = None
    created_by: str | None = Field(default=None, max_length=120)

    @field_validator("effective_from")
    @classmethod
    def _normalise_effective_from(cls, value: datetime) -> datetime:
        return as_utc(value)

    def resolved_org_id(self) -> UUID:
        return self.org_id or get_settings().default_org_id


class RuleVersionUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    rule_json: dict[str, Any] | None = None
    summary_md: str | None = Field(default=None, min_length=1, max_length=20000)
    effective_from: datetime | None = None
    site_id: UUID | None = None

    @field_validator("effective_from")
    @classmethod
    def _normalise_effective_from(cls, value: datetime | None) -> datetime | None:
        return None if value is None else as_utc(value)

    def has_changes(self) -> bool:
        return bool(self.model_fields_set)


class RuleVersionOut(UtcModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    org_id: UUID
    site_id: UUID | None
    version_code: str
    title: str
    rule_json: dict[str, Any]
    summary_md: str
    status: VersionStatus
    effective_from: datetime
    published_at: datetime | None
    published_by: str | None
    created_at: datetime
    created_by: str | None
    updated_at: datetime


class RuleVersionListOut(BaseModel):
    items: list[RuleVersionOut]
    total: int


class PublicRuleVersionOut(UtcModel):
    """Public projection: no operator identity, no draft leakage."""

    id: UUID
    version_code: str
    title: str
    rule_json: dict[str, Any]
    summary_md: str
    status: VersionStatus
    effective_from: datetime
    published_at: datetime | None
    is_effective: bool


class PublicRulesOut(UtcModel):
    org_id: UUID
    server_time: datetime
    notice_period_days: int
    active: PublicRuleVersionOut | None
    scheduled: list[PublicRuleVersionOut]


class PublicHistoryOut(UtcModel):
    org_id: UUID
    server_time: datetime
    items: list[PublicRuleVersionOut]
    total: int


class SwitchRequest(BaseModel):
    now: datetime | None = None

    @field_validator("now")
    @classmethod
    def _normalise_now(cls, value: datetime | None) -> datetime | None:
        return None if value is None else as_utc(value)


class SwitchResultOut(UtcModel):
    switched_at: datetime
    activated: list[str]
    retired: list[str]


class PublishOut(UtcModel):
    version: RuleVersionOut
    min_effective_from: datetime
    notice_period_days: int
