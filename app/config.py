"""Runtime configuration. Every setting comes from the process environment."""

from __future__ import annotations

from functools import lru_cache
from uuid import UUID

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-only settings (no config files, no secrets in the repo)."""

    model_config = SettingsConfigDict(env_file=None, extra="ignore", case_sensitive=False)

    app_name: str = "member-space-reward-rule-service"
    env: str = Field(default="dev", description="dev / test / prod")
    database_url: str = Field(default="", description="SQLAlchemy URL, e.g. postgresql+psycopg://USER:PASS@HOST:5432/DB")
    default_org_id: UUID = UUID("00000000-0000-0000-0000-000000000001")
    default_site_id: UUID | None = None
    notice_period_days: int = 7
    # Admin guard is a stub until the platform SSO/RBAC order lands (see README).
    admin_auth_mode: str = Field(default="stub", description="stub | token")
    admin_api_token: str = Field(default="", description="required when admin_auth_mode=token")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    """Testing hook: drop the cached Settings so env changes are picked up."""
    get_settings.cache_clear()
