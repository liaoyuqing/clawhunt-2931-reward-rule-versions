"""ORM models. Business tables carry the platform-wide audit columns."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

RULE_STATUSES = ("draft", "scheduled", "active", "retired")
PUBLISHED_STATUSES = ("scheduled", "active", "retired")


class Base(DeclarativeBase):
    pass


class RewardRuleVersion(Base):
    """One immutable-after-publish version of the referral reward rules."""

    __tablename__ = "reward_rule_versions"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    version_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    rule_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    summary_md: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','scheduled','active','retired')",
            name="ck_reward_rule_versions_status",
        ),
        Index(
            "uq_reward_rule_versions_org_code",
            "org_id",
            "version_code",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_reward_rule_versions_active_org",
            "org_id",
            unique=True,
            postgresql_where=text("status = 'active' AND deleted_at IS NULL"),
        ),
        Index("ix_reward_rule_versions_org_status", "org_id", "status"),
        Index("ix_reward_rule_versions_effective_from", "effective_from"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<RewardRuleVersion {self.version_code} {self.status}>"
