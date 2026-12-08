"""Admin guard stub. Replace with the platform SSO/RBAC middleware when it lands."""

from __future__ import annotations

import os

from fastapi import Header

from .config import get_settings
from .errors import api_error


def _auth_mode() -> str:
    return (os.environ.get("ADMIN_AUTH_MODE") or get_settings().admin_auth_mode or "stub").lower()


def _api_token() -> str:
    return os.environ.get("ADMIN_API_TOKEN") or get_settings().admin_api_token or ""


def require_admin(x_admin_token: str | None = Header(default=None, alias="X-Admin-Token")) -> str:
    """Return the acting principal, or raise 401/403/503."""
    mode = _auth_mode()
    if mode == "stub":
        return "stub:platform-admin"
    if mode != "token":
        raise api_error(
            503,
            "ADMIN_AUTH_NOT_CONFIGURED",
            f"unsupported ADMIN_AUTH_MODE '{mode}'; expected 'stub' or 'token'",
        )
    token = _api_token()
    if not token:
        raise api_error(
            503,
            "ADMIN_AUTH_NOT_CONFIGURED",
            "ADMIN_AUTH_MODE=token requires ADMIN_API_TOKEN to be set",
        )
    if not x_admin_token:
        raise api_error(401, "ADMIN_UNAUTHORIZED", "missing X-Admin-Token header")
    if x_admin_token != token:
        raise api_error(403, "ADMIN_FORBIDDEN", "invalid admin token")
    return "token:platform-admin"
