"""reward_rule_versions: versioned referral reward rules

Revision ID: 0001_reward_rule_versions
Revises:
Create Date: 2026-12-08
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_reward_rule_versions"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "reward_rule_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("version_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("rule_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("summary_md", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by", sa.String(length=120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=120), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('draft','scheduled','active','retired')",
            name="ck_reward_rule_versions_status",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_reward_rule_versions_org_id",
        "reward_rule_versions",
        ["org_id"],
        unique=False,
    )
    op.create_index(
        "ix_reward_rule_versions_org_status",
        "reward_rule_versions",
        ["org_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_reward_rule_versions_effective_from",
        "reward_rule_versions",
        ["effective_from"],
        unique=False,
    )
    op.create_index(
        "uq_reward_rule_versions_org_code",
        "reward_rule_versions",
        ["org_id", "version_code"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "uq_reward_rule_versions_active_org",
        "reward_rule_versions",
        ["org_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active' AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_reward_rule_versions_active_org",
        table_name="reward_rule_versions",
        postgresql_where=sa.text("status = 'active' AND deleted_at IS NULL"),
    )
    op.drop_index(
        "uq_reward_rule_versions_org_code",
        table_name="reward_rule_versions",
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.drop_index("ix_reward_rule_versions_effective_from", table_name="reward_rule_versions")
    op.drop_index("ix_reward_rule_versions_org_status", table_name="reward_rule_versions")
    op.drop_index("ix_reward_rule_versions_org_id", table_name="reward_rule_versions")
    op.drop_table("reward_rule_versions")
